"""Qt instrument workspace. All scientific operations run in the SDK."""
import json, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as W
import pyqtgraph as pg
from . import Project, Engine
from .engine import REGISTRY
from .experiments import catalog, make, tone
from .core.types import Signal, ValidationError
from .core.spectrum import Spectrum, decibels
from .core.timefreq import TimeFrequency
from .core.filters import FilterSpec
from .core.correlation import metrics

def minmax(x,y,buckets=2000):
    if len(x)<=2*buckets: return x,y
    points=[]
    for a in np.array_split(np.arange(len(x)),buckets):
        points.extend(sorted({int(a[np.argmin(y[a])]),int(a[np.argmax(y[a])])}))
    return x[points],y[points]

class Bridge(QtCore.QObject):
    completed=QtCore.Signal(int,object,object)
    progress=QtCore.Signal(int,int,int)

class Studio(W.QMainWindow):
    def __init__(self,project=None):
        super().__init__()
        self.setWindowTitle("AetherSignal | Scientific DSP laboratory")
        self.resize(1440,900); self.setMinimumSize(900,620)
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix="asig")
        self.bridge=Bridge(self); self.bridge.completed.connect(self.finished); self.bridge.progress.connect(self.progress)
        self.token=0; self.stop=threading.Event(); self.run_result=None; self.run_revision=-1; self.revision=0; self.history=[]; self.future=[]; self.dirty=False; self.path=None; self.dark=True
        self.examples=catalog(); self.project=project or self.examples["fourier"]
        self.toolbar=self.addToolBar("Project and run"); self.toolbar.setMovable(False)
        for text,shortcut,fn in [("New","Ctrl+N",self.new),("Open","Ctrl+O",self.open),("Save","Ctrl+S",self.save),("Undo","Ctrl+Z",self.undo),("Redo","Ctrl+Y",self.redo),("Run","F5",self.run),("Cancel","Esc",self.cancel),("Export","Ctrl+E",self.export),("Theme","Ctrl+T",self.theme)]:
            action=self.toolbar.addAction(text); action.setShortcut(shortcut); action.triggered.connect(fn)
        self.toolbar.addSeparator(); self.progressbar=W.QProgressBar(); self.progressbar.setMaximumWidth(110); self.toolbar.addWidget(self.progressbar)
        self.tabs=W.QTabWidget(); self.setCentralWidget(self.tabs)
        self.graph=pg.GraphicsLayoutWidget(); self.graph.setBackground("#111c2c"); self.view=self.graph.addViewBox(lockAspect=True,enableMenu=False); self.view.invertY(True); self.tabs.addTab(self.graph,"Signal graph")
        self.plots=pg.GraphicsLayoutWidget(); self.tabs.addTab(self.plots,"Instruments")
        self.detail=W.QPlainTextEdit(); self.detail.setReadOnly(True); self.tabs.addTab(self.detail,"Measurements")
        left=W.QWidget(); l=W.QVBoxLayout(left)
        l.addWidget(W.QLabel("EXPERIMENT LIBRARY")); self.library=W.QComboBox()
        for k,v in self.examples.items(): self.library.addItem(v.document["title"],k)
        self.library.setCurrentIndex(self.library.findData(self.project.document["project_id"]))
        l.addWidget(self.library); b=W.QPushButton("Load experiment"); b.clicked.connect(self.load_example); l.addWidget(b)
        l.addWidget(W.QLabel("NODE PALETTE")); self.palette=W.QComboBox(); self.palette.addItems(sorted(k for k in REGISTRY if k!="samples")); l.addWidget(self.palette)
        b=W.QPushButton("Add node"); b.clicked.connect(self.add_node); l.addWidget(b)
        self.nodes=W.QListWidget(); self.nodes.currentTextChanged.connect(self.inspect_node); l.addWidget(self.nodes)
        b=W.QPushButton("Delete selected node"); b.clicked.connect(self.delete_node); l.addWidget(b)
        self.dock("Library & nodes",left,QtCore.Qt.DockWidgetArea.LeftDockWidgetArea)
        right=W.QWidget(); layout=W.QVBoxLayout(right)
        layout.addWidget(W.QLabel("NODE PARAMETERS · JSON values")); self.params=W.QPlainTextEdit(); self.params.setAccessibleName("Selected node parameters"); layout.addWidget(self.params)
        b=W.QPushButton("Apply parameters"); b.clicked.connect(self.apply_params); layout.addWidget(b)
        layout.addWidget(W.QLabel("CONNECT TYPED PORTS")); self.src=W.QComboBox(); self.dst=W.QComboBox(); self.dst.currentTextChanged.connect(self.ports)
        self.port=W.QComboBox()
        for x in (self.src,self.dst,self.port): layout.addWidget(x)
        b=W.QPushButton("Connect source → input"); b.clicked.connect(self.connect_nodes); layout.addWidget(b)
        self.edges=W.QListWidget(); layout.addWidget(self.edges)
        b=W.QPushButton("Remove edge"); b.clicked.connect(self.remove_edge); layout.addWidget(b)
        b=W.QPushButton("Toggle selected output"); b.clicked.connect(self.toggle_output); layout.addWidget(b)
        self.dock("Inspector",right,QtCore.Qt.DockWidgetArea.RightDockWidgetArea)
        bottom=W.QWidget(); bl=W.QVBoxLayout(bottom); self.log=W.QListWidget(); self.log.setMaximumHeight(100); bl.addWidget(self.log)
        self.dock("Run history and diagnostics",bottom,QtCore.Qt.DockWidgetArea.BottomDockWidgetArea)
        self.setStyleSheet("QMainWindow,QWidget {background:#162235;color:#e5edf8} QPlainTextEdit,QListWidget,QComboBox {background:#0d1725;color:#e5edf8} QPushButton,QToolButton {padding:5px;} QDockWidget::title {background:#23364d;padding:5px;}")
        self.refresh()
        self.statusBar().showMessage("CPU • offline • exact rational sample clocks")
    def dock(self,title,widget,area):
        d=W.QDockWidget(title,self); d.setWidget(widget); self.addDockWidget(area,d); return d
    def error(self,e): self.log.addItem(str(e)); self.statusBar().showMessage(str(e),10000)
    def confirm(self):
        return not self.dirty or W.QMessageBox.question(self,"Unsaved project","Discard unsaved edits?")==W.QMessageBox.StandardButton.Yes
    def change(self,p,remember=True):
        if remember: self.history.append(self.project); self.future.clear()
        self.project=p; self.revision+=1; self.token+=1; self.stop.set(); self.dirty=True; self.refresh(); self.statusBar().showMessage("Project edited — previous output is stale")
    def undo(self):
        if self.history:
            self.future.append(self.project); self.change(self.history.pop(),False)
    def redo(self):
        if self.future:
            self.history.append(self.project); self.change(self.future.pop(),False)
    def new(self):
        if self.confirm():
            self.change(make("untitled","New experiment",[tone("source",440)],[],["source"])); self.path=None
    def load_example(self):
        if self.confirm():
            self.change(self.examples[self.library.currentData()]); self.path=None; self.dirty=False
    def open(self):
        if not self.confirm(): return
        path,_=W.QFileDialog.getOpenFileName(self,"Open project","","AetherSignal (*.asig *.json)")
        if path:
            try: self.change(Project.load(path)); self.path=path; self.dirty=False
            except Exception as e: self.error(e)
    def save(self):
        path=self.path
        if not path: path,_=W.QFileDialog.getSaveFileName(self,"Save project","","AetherSignal (*.asig)")
        if path:
            if not Path(path).suffix: path+=".asig"
            try: self.project.save(path,overwrite=Path(path).exists()); self.path=path; self.dirty=False
            except Exception as e: self.error(e)
    def refresh(self):
        d=self.project.document; prev=self.nodes.currentItem().text() if self.nodes.currentItem() else None
        self.nodes.clear(); self.src.clear(); self.dst.clear(); self.edges.clear()
        for n in d["nodes"]:
            self.nodes.addItem(n["id"]); self.src.addItem(n["id"]); self.dst.addItem(n["id"])
        for e in d["edges"]: self.edges.addItem(e["source"]+" → "+e["target"])
        match=self.nodes.findItems(prev or "",QtCore.Qt.MatchFlag.MatchExactly)
        if match: self.nodes.setCurrentItem(match[0])
        else: self.nodes.setCurrentRow(0)
        self.draw_graph(d)
    def draw_graph(self,d):
        self.view.clear(); positions={}
        for i,n in enumerate(d["nodes"]): positions[n["id"]]=(200*(i%4),105*(i//4))
        for e in d["edges"]:
            a=positions[e["source"].split(".")[0]]; b=positions[e["target"].split(".")[0]]
            self.view.addItem(pg.PlotCurveItem([a[0]+145,b[0]],[a[1]+24,b[1]+24],pen=pg.mkPen("#4c94bc",width=2)))
        for n in d["nodes"]:
            x,y=positions[n["id"]]; rect=W.QGraphicsRectItem(x,y,145,48); rect.setPen(pg.mkPen("#4aa9d3",width=1.5)); rect.setBrush(pg.mkBrush("#24465e")); self.view.addItem(rect)
            label=pg.TextItem(n["id"]+"\n"+n["kind"]+("  ●" if n["id"]+".out" in d["outputs"] else ""),color="#e8f4ff"); label.setPos(x+7,y+3); self.view.addItem(label)
        self.view.autoRange(padding=.15)
    def selected(self):
        return self.nodes.currentItem().text() if self.nodes.currentItem() else ""
    def inspect_node(self,id):
        n=next((x for x in self.project.document["nodes"] if x["id"]==id),None)
        self.params.setPlainText(json.dumps(n["params"],indent=2) if n else "")
    def apply_params(self):
        try:
            from .project import strict_json
            d=self.project.document; n=next(n for n in d["nodes"] if n["id"]==self.selected()); n["params"]=strict_json(self.params.toPlainText().encode()); p=self.project.edited(d)
            self.change(p)
        except Exception as e: self.error(e)
    def ports(self,id):
        self.port.clear()
        n=next((n for n in self.project.document["nodes"] if n["id"]==id),None)
        if n: self.port.addItems(list(REGISTRY[n["kind"]][0]))
    def add_node(self):
        d=self.project.document; kind=self.palette.currentText(); i=1
        while any(n["id"]==f"{kind}_{i}" for n in d["nodes"]): i+=1
        import inspect
        sig=REGISTRY[kind][3]; excluded=REGISTRY[kind][4]
        defaults={"n":8000,"frequency_hz":440,"f0":100,"f1":1000,"taps":101,"cutoff_hz":1000,"fs":8000,"family":"butter","order":4,"btype":"lowpass","q":30,"up":1,"down":2,"fc":1000,"deviation":100,"samples":17}
        params={k:(defaults.get(k,0) if v.default is inspect.Parameter.empty else v.default) for k,v in inspect.signature(sig).parameters.items() if k not in excluded}
        if "clock" in excluded: params["fs"]={"num":8000,"den":1}
        d["nodes"].append({"id":f"{kind}_{i}","kind":kind,"params":params}); self.change(self.project.edited(d)); self.nodes.setCurrentRow(self.nodes.count()-1)
    def delete_node(self):
        d=self.project.document; id=self.selected()
        if len(d["nodes"])<=1: return self.error("At least one node required")
        d["nodes"]=[n for n in d["nodes"] if n["id"]!=id]
        d["edges"]=[e for e in d["edges"] if all(not e[k].startswith(id+".") for k in ("source","target"))]
        d["outputs"]=[o for o in d["outputs"] if o!=id+".out"] or [d["nodes"][0]["id"]+".out"]
        self.change(self.project.edited(d))
    def connect_nodes(self):
        d=self.project.document; a,b,p=self.src.currentText(),self.dst.currentText(),self.port.currentText()
        try:
            nodes={n["id"]:n for n in d["nodes"]}; ports=REGISTRY[nodes[b]["kind"]][0]
            if a==b or p not in ports or REGISTRY[nodes[a]["kind"]][1]!=ports[p]: raise ValidationError("incompatible typed ports")
            # Refuse known incompatible source clocks without inserting conversion.
            if "fs" in nodes[a]["params"] and isinstance(nodes[a]["params"]["fs"],dict):
                from .engine import clock
                ca=clock(nodes[a]["params"]["fs"])
                for other in d["edges"]:
                    if other["target"].startswith(b+"."):
                        op=nodes[other["source"].split(".")[0]]["params"].get("fs")
                        if isinstance(op,dict) and clock(op)!=ca: raise ValidationError("incompatible sample clocks; insert resampler")
            e={"source":a+".out","target":b+"."+p}
            if any(x["target"]==e["target"] for x in d["edges"]): raise ValidationError("input already connected")
            d["edges"].append(e)
            from graphlib import TopologicalSorter
            deps={n:set() for n in nodes}
            for x in d["edges"]: deps[x["target"].split(".")[0]].add(x["source"].split(".")[0])
            list(TopologicalSorter(deps).static_order())
            self.change(self.project.edited(d))
        except Exception as e: self.error(e)
    def remove_edge(self):
        row=self.edges.currentRow()
        if row>=0:
            d=self.project.document; d["edges"].pop(row); self.change(self.project.edited(d))
    def toggle_output(self):
        d=self.project.document; o=self.selected()+".out"
        if o in d["outputs"]:
            if len(d["outputs"])==1: return self.error("At least one output required")
            d["outputs"].remove(o)
        else: d["outputs"].append(o)
        self.change(self.project.edited(d))
    def run(self):
        self.stop.set(); self.stop=threading.Event(); stop=self.stop; self.token+=1; token=self.token; p=self.project
        self.progressbar.setValue(0)
        def work():
            try: result=Engine().run(p,stop.is_set,lambda a,b:self.bridge.progress.emit(token,a,b)); self.bridge.completed.emit(token,result,None)
            except Exception as e: self.bridge.completed.emit(token,None,str(e))
        self.executor.submit(work); self.statusBar().showMessage("Running CPU experiment…")
    def progress(self,token,a,b):
        if token==self.token: self.progressbar.setValue(round(100*a/b))
    def cancel(self):
        self.stop.set(); self.token+=1; self.statusBar().showMessage("Cancelled — last completed result retained")
    def finished(self,token,result,error):
        if token!=self.token: return
        if error: self.error(error); return
        self.run_result=result; self.run_revision=self.revision; self.progressbar.setValue(100); self.log.addItem("Completed "+result.run_id[:16]); self.render(); self.tabs.setCurrentWidget(self.plots)
    def render(self):
        self.plots.clear(); lines=[]; i=0
        colors=["#46c7e9","#f6b95d","#b8a5ee","#65caa3"]
        for k,v in self.run_result.outputs.items():
            if isinstance(v,FilterSpec): lines.append(f"{k}: {v.label}, delay {v.delay_samples} samples, poles {v.poles}"); continue
            p=self.plots.addPlot(row=i,col=0,title=k); i+=1; p.showGrid(x=True,y=True,alpha=.2)
            if isinstance(v,Signal):
                p.setLabel("bottom","Time",units="s"); p.setLabel("left",", ".join(v.units))
                for j,a in enumerate(v.data):
                    x,y=minmax(v.time,a.real); p.plot(x,y,pen=pg.mkPen(colors[j%4],width=1.5))
                    if np.iscomplexobj(a): x,y=minmax(v.time,a.imag); p.plot(x,y,pen=pg.mkPen(colors[(j+1)%4],style=QtCore.Qt.PenStyle.DashLine))
                cur=pg.InfiniteLine(pos=v.time[0],movable=True,pen="#f6b95d"); p.addItem(cur)
                def read_cursor(line,s=v,name=k):
                    n=int(np.clip(round((line.value()-float(s.clock.t0))*float(s.clock.rate)),0,s.n-1)); self.statusBar().showMessage(f"{name} sample {n}: {s.data[:,n]}")
                cur.sigPositionChanged.connect(read_cursor); lines.append(f"{k}: fs={v.clock.rate} Hz, N={v.n}, RMS={metrics(v)['rms']}")
            elif isinstance(v,Spectrum):
                p.setLabel("bottom","Frequency",units="Hz"); p.setLabel("left",", ".join(v.units))
                order=np.argsort(v.frequency_hz)
                for j,a in enumerate(v.values): p.plot(v.frequency_hz[order],a[order],pen=colors[j%4])
                lines.append(f"{k}: {v.scale}; bin={v.metadata['bin_hz']:.6g} Hz; ENBW={v.metadata['enbw_hz']} Hz")
            elif isinstance(v,TimeFrequency):
                p.setLabel("bottom","Time",units="s"); p.setLabel("left","Frequency",units="Hz")
                image=pg.ImageItem(axisOrder="row-major"); image.setImage(10*np.log10(np.maximum(v.power[0],1e-16)),autoLevels=False,levels=(-100,0)); image.setLookupTable(pg.colormap.get("viridis").getLookupTable())
                dt=v.time_s[1]-v.time_s[0]; df=v.frequency_hz[1]-v.frequency_hz[0]
                image.setRect(QtCore.QRectF(v.time_s[0]-dt/2,v.frequency_hz[0]-df/2,len(v.time_s)*dt,len(v.frequency_hz)*df)); p.addItem(image)
                lines.append(f"{k}: PSD dB re 1 unit²/Hz, display -100…0 dB; padded frames {int((~v.valid_mask).sum())}")
            elif isinstance(v,dict) and "received" in v:
                z=v["received"]; p.plot(z.real,z.imag,pen=None,symbol="o",symbolSize=3,symbolBrush=colors[0]); p.setAspectLocked(True); p.setLabel("bottom","I"); p.setLabel("left","Q"); lines.append(f"{k}: BER={v['ber']:.6g}, EVM={v['evm']:.6g}, bits={v['bits']}")
            elif isinstance(v,dict) and "response" in v:
                p.plot(v["frequency_hz"],20*np.log10(np.maximum(abs(v["response"]),1e-8)),pen=colors[1]); p.setLabel("bottom","Frequency",units="Hz"); p.setLabel("left","Magnitude",units="dB")
                z=self.plots.addPlot(row=i,col=0,title="Pole plane"); i+=1; theta=np.linspace(0,2*np.pi,300); z.plot(np.cos(theta),np.sin(theta),pen="#8aa0b7"); poles=v["poles"]; z.plot(poles.real,poles.imag,pen=None,symbol="x",symbolBrush=colors[1]); z.setAspectLocked(True)
            elif isinstance(v,tuple):
                p.plot(v[0],abs(v[1][0]),pen=colors[0]); p.setLabel("bottom","Lag",units="samples")
            elif isinstance(v,np.ndarray): p.plot(np.asarray(v[0]).real,pen=colors[0])
            else: lines.append(f"{k}: {v}")
        self.detail.setPlainText("\n".join(lines)+f"\n\nRun ID: {self.run_result.run_id}")
    def export(self):
        if self.run_result is None: return self.error("Run a project first")
        if self.run_revision!=self.revision and W.QMessageBox.question(self,"Stale result","Export last completed revision, not current project?")!=W.QMessageBox.StandardButton.Yes: return
        path,_=W.QFileDialog.getSaveFileName(self,"New export directory")
        if path:
            try: self.run_result.export(path,("npz","csv","svg","png"))
            except Exception as e: self.error(e)
    def theme(self):
        self.dark=not self.dark; self.setStyleSheet("QWidget {background:#162235;color:#e5edf8}" if self.dark else "")
        self.graph.setBackground("#111c2c" if self.dark else "#f4f7fb"); self.plots.setBackground("#111c2c" if self.dark else "#f4f7fb")
    def closeEvent(self,event):
        if not self.confirm(): event.ignore(); return
        self.stop.set(); self.token+=1; self.executor.shutdown(wait=True,cancel_futures=True); event.accept()

def launch(project=None):
    app=W.QApplication.instance() or W.QApplication([])
    pg.setConfigOptions(antialias=True,useOpenGL=False)
    w=Studio(Project.load(project) if project else None); w.show()
    return app.exec()
