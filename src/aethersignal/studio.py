"""Qt instrument workspace. All scientific operations run in the SDK."""
import json, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as W
import pyqtgraph as pg
from . import Project, Engine
from .engine import REGISTRY
from .experiments import catalog, make, tone, iter_sweep, measurements, EXPLANATIONS
from .core.types import Signal, ValidationError
from .core.spectrum import Spectrum, decibels
from .core.timefreq import TimeFrequency
from .core.filters import FilterSpec
from .core.correlation import metrics

def minmax(x,y,buckets=2000):
    if len(x)<=2*buckets: return x,y
    points=[]
    bounds=np.linspace(0,len(x),buckets+1,dtype=int)
    for start,end in zip(bounds[:-1],bounds[1:]):
        if end>start:
            a=y[start:end]
            points.extend(sorted({start+int(np.argmin(a)),start+int(np.argmax(a))}))
    return x[points],y[points]

def viewport_envelope(x,y,lo,hi,buckets=2000):
    """Display actual samples inside viewport, retaining extrema and boundary neighbors."""
    left=max(0,int(np.searchsorted(x,lo,"left"))-1); right=min(len(x),int(np.searchsorted(x,hi,"right"))+1)
    if left>=right: return x[:0],y[:0],left,right
    a,b=minmax(x[left:right],y[left:right],buckets)
    return a,b,left,right

class GraphNode(W.QGraphicsRectItem):
    def __init__(self,id,x,y,selected,moved):
        super().__init__(0,0,145,48); self.id=id; self.selected=selected; self.moved=moved
        self.setPos(x,y)
        flags=W.QGraphicsItem.GraphicsItemFlag
        self.setFlag(flags.ItemIsMovable); self.setFlag(flags.ItemIsSelectable)
        self.setFlag(flags.ItemSendsGeometryChanges)
    def mousePressEvent(self,event):
        self.selected(self.id); super().mousePressEvent(event)
    def itemChange(self,change,value):
        if change==W.QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged: self.moved(self.id,value)
        return super().itemChange(change,value)

class Bridge(QtCore.QObject):
    completed=QtCore.Signal(int,object,object)
    progress=QtCore.Signal(int,int,int)
    auxiliary=QtCore.Signal(int,str,object,object)

class Studio(W.QMainWindow):
    def __init__(self,project=None):
        super().__init__()
        self.setWindowTitle("AetherSignal | Scientific DSP laboratory")
        self.resize(1440,900); self.setMinimumSize(900,620)
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix="asig")
        self.bridge=Bridge(self); self.bridge.completed.connect(self.finished); self.bridge.progress.connect(self.progress); self.bridge.auxiliary.connect(self.auxiliary_finished)
        self.token=0; self.pending=None; self.positions={}; self.node_items={}; self.edge_items=[]; self.cursors=[]; self.stop=threading.Event(); self.run_result=None; self.run_revision=-1; self.revision=0; self.history=[]; self.future=[]; self.dirty=False; self.path=None; self.dark=True; self.baseline=None; self.sweep_rows=[]; self.active_kind=None; self.closing=False; self.phasor_signals={}; self.phasor_bound=1.; self.waveform_timers=[]; self.copy_buffer=None; self.settings=QtCore.QSettings("AetherLab","AetherSignal")
        import os
        if os.environ.get("AETHERSIGNAL_TEST_SETTINGS"): self.settings=QtCore.QSettings(os.environ["AETHERSIGNAL_TEST_SETTINGS"],QtCore.QSettings.Format.IniFormat)
        self.examples=catalog(); self.project=project or self.examples["fourier"]
        self.toolbar=self.addToolBar("Project and run"); self.toolbar.setMovable(False)
        for text,shortcut,fn in [("New","Ctrl+N",self.new),("Open","Ctrl+O",self.open),("Import","Ctrl+I",self.import_samples),("Save","Ctrl+S",self.save),("Undo","Ctrl+Z",self.undo),("Redo","Ctrl+Y",self.redo),("Run","F5",self.run),("Cancel","Esc",self.cancel),("Export","Ctrl+E",self.export),("Movie","Ctrl+M",self.movie),("Theme","Ctrl+T",self.theme)]:
            action=self.toolbar.addAction(text); action.setShortcut(shortcut); action.triggered.connect(fn)
        self.toolbar.addSeparator()
        self.db=W.QCheckBox("Spectrum dB"); self.db.stateChanged.connect(self.redisplay); self.toolbar.addWidget(self.db)
        self.reference=W.QDoubleSpinBox(); self.reference.setDecimals(6); self.reference.setRange(.000001,1e9); self.reference.setValue(1); self.reference.setPrefix("Ref "); self.reference.valueChanged.connect(self.redisplay); self.toolbar.addWidget(self.reference)
        self.channel=W.QComboBox(); self.channel.addItems(["All channels"]+[str(i) for i in range(1,17)]); self.channel.setAccessibleName("Display channel"); self.channel.currentIndexChanged.connect(self.redisplay)
        self.log_frequency=W.QCheckBox("Positive log f"); self.log_frequency.stateChanged.connect(self.redisplay)
        self.auto_run=W.QCheckBox("Auto-run"); self.auto_run.setAccessibleName("Debounced automatic execution"); self.auto_run.setToolTip("Debounced execution after edits")
        self.edit_timer=QtCore.QTimer(self); self.edit_timer.setSingleShot(True); self.edit_timer.setInterval(350); self.edit_timer.timeout.connect(self.run)
        self.progressbar=W.QProgressBar(); self.progressbar.setMaximumWidth(110); self.toolbar.addWidget(self.progressbar)
        self.tabs=W.QTabWidget(); self.setCentralWidget(self.tabs)
        self.graph=pg.GraphicsLayoutWidget(); self.graph.setBackground("#111c2c"); self.view=self.graph.addViewBox(lockAspect=True,enableMenu=False); self.view.invertY(True); self.tabs.addTab(self.graph,"Signal graph")
        self.plots=pg.GraphicsLayoutWidget(); self.plot_scroll=W.QScrollArea(); self.plot_scroll.setWidgetResizable(True); self.plot_scroll.setWidget(self.plots); self.tabs.addTab(self.plot_scroll,"Instruments")
        comparison=W.QWidget(); comparison_layout=W.QVBoxLayout(comparison)
        controls=W.QHBoxLayout(); b=W.QPushButton("Pin current spectrum"); b.clicked.connect(self.pin_spectrum); controls.addWidget(b)
        self.comparison_select=W.QComboBox(); self.comparison_select.currentTextChanged.connect(self.draw_comparison); controls.addWidget(self.comparison_select)
        comparison_layout.addLayout(controls); self.comparison_plot=pg.PlotWidget(); comparison_layout.addWidget(self.comparison_plot)
        self.comparison_status=W.QLabel("Run a spectrum experiment and pin a baseline."); self.comparison_status.setWordWrap(True); comparison_layout.addWidget(self.comparison_status)
        self.tabs.addTab(comparison,"Compare")
        sweeps=W.QWidget(); sl=W.QVBoxLayout(sweeps)
        sr=W.QHBoxLayout(); self.sweep_param=W.QLineEdit("y.mu"); self.sweep_param.setAccessibleName("Sweep node.parameter"); self.sweep_values=W.QLineEdit("0.2,0.5,0.8"); self.sweep_values.setAccessibleName("Sweep JSON values")
        sr.addWidget(W.QLabel("Parameter")); sr.addWidget(self.sweep_param); sr.addWidget(W.QLabel("Values")); sr.addWidget(self.sweep_values)
        b=W.QPushButton("Run sweep"); b.clicked.connect(self.start_sweep); sr.addWidget(b); sl.addLayout(sr)
        mr=W.QHBoxLayout(); self.sweep_output=W.QLineEdit(); self.sweep_output.setPlaceholderText("Auto or node.out"); self.sweep_metric=W.QComboBox(); self.sweep_metric.addItems(["Auto","RMS","Peak","At frequency","BER"]); self.sweep_hz=W.QDoubleSpinBox(); self.sweep_hz.setRange(-1e9,1e9); self.sweep_hz.setDecimals(4); self.sweep_hz.setValue(900); self.sweep_hz.setSuffix(" Hz"); mr.addWidget(W.QLabel("Output / metric")); mr.addWidget(self.sweep_output); mr.addWidget(self.sweep_metric); mr.addWidget(self.sweep_hz); sl.addLayout(mr)
        self.sweep_plot=pg.PlotWidget(); sl.addWidget(self.sweep_plot)
        self.sweep_table=W.QTableWidget(0,4); self.sweep_table.setHorizontalHeaderLabels(["Parameter","Status","Metric","Value"]); self.sweep_table.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch); sl.addWidget(self.sweep_table)
        self.tabs.addTab(sweeps,"Sweep")
        ph=W.QWidget(); pl=W.QVBoxLayout(ph); phrow=W.QHBoxLayout()
        self.phasor_select=W.QComboBox(); self.phasor_select.currentTextChanged.connect(self.phasor_reset); phrow.addWidget(self.phasor_select)
        self.phasor_slider=W.QSlider(QtCore.Qt.Orientation.Horizontal); self.phasor_slider.valueChanged.connect(self.draw_phasor); phrow.addWidget(self.phasor_slider)
        pb=W.QPushButton("Play / pause"); pb.clicked.connect(self.toggle_phasor); phrow.addWidget(pb); pl.addLayout(phrow)
        self.phasor_plot=pg.PlotWidget(); self.phasor_plot.setAspectLocked(True); pl.addWidget(self.phasor_plot)
        self.phasor_label=W.QLabel("Run a complex signal experiment."); pl.addWidget(self.phasor_label); self.tabs.addTab(ph,"Phasor")
        self.phasor_timer=QtCore.QTimer(self); self.phasor_timer.setInterval(40); self.phasor_timer.timeout.connect(self.advance_phasor)
        filters=W.QWidget(); fl=W.QVBoxLayout(filters); fr=W.QHBoxLayout()
        self.filter_a=W.QComboBox(); self.filter_b=W.QComboBox(); self.filter_mode=W.QComboBox(); self.filter_mode.addItems(["causal","zero_phase"])
        self.pinned_filter=None
        fb=W.QPushButton("Pin first design"); fb.clicked.connect(self.pin_filter)
        for w in (self.filter_a,self.filter_b,self.filter_mode,fb): fr.addWidget(w)
        fl.addLayout(fr); self.filter_plot=pg.PlotWidget(); fl.addWidget(self.filter_plot)
        self.filter_label=W.QLabel("Compare designs at equal sample rate."); fl.addWidget(self.filter_label)
        for w in (self.filter_a,self.filter_b,self.filter_mode): w.currentTextChanged.connect(self.draw_filters)
        self.tabs.addTab(filters,"Filter compare")
        self.detail=W.QPlainTextEdit(); self.detail.setReadOnly(True); self.tabs.addTab(self.detail,"Measurements")
        left=W.QWidget(); l=W.QVBoxLayout(left)
        l.addWidget(W.QLabel("EXPERIMENT LIBRARY")); self.library=W.QComboBox()
        for k,v in self.examples.items(): self.library.addItem(v.document["title"],k)
        self.library.setCurrentIndex(self.library.findData(self.project.document["project_id"]))
        l.addWidget(self.library); self.seed=W.QLineEdit(str(self.project.document["root_seed"])); self.seed.setAccessibleName("Root random seed"); self.seed.editingFinished.connect(self.apply_seed); l.addWidget(W.QLabel("ROOT SEED")); l.addWidget(self.seed); self.explanation=W.QLabel(); self.explanation.setWordWrap(True); l.addWidget(self.explanation); b=W.QPushButton("Load experiment"); b.clicked.connect(self.load_example); l.addWidget(b)
        l.addWidget(W.QLabel("NODE PALETTE")); self.palette=W.QComboBox(); self.palette.addItems(sorted(k for k in REGISTRY if k!="samples")); self.palette.setEditable(True); self.palette.setInsertPolicy(W.QComboBox.InsertPolicy.NoInsert); l.addWidget(self.palette)
        b=W.QPushButton("Add node"); b.clicked.connect(self.add_node); l.addWidget(b)
        self.nodes=W.QListWidget(); self.nodes.setSelectionMode(W.QAbstractItemView.SelectionMode.ExtendedSelection); self.nodes.currentTextChanged.connect(self.inspect_node); l.addWidget(self.nodes)
        b=W.QPushButton("Duplicate selected node"); b.clicked.connect(self.duplicate_node); l.addWidget(b)
        b=W.QPushButton("Delete selected node"); b.clicked.connect(self.delete_node); l.addWidget(b)
        b=W.QPushButton("Fit graph"); b.clicked.connect(lambda:self.view.autoRange(padding=.15)); l.addWidget(b)
        b=W.QPushButton("Copy selection"); b.clicked.connect(self.copy_nodes); l.addWidget(b)
        b=W.QPushButton("Paste selection"); b.clicked.connect(self.paste_nodes); l.addWidget(b)
        self.library_dock=self.dock("Library & nodes",left,QtCore.Qt.DockWidgetArea.LeftDockWidgetArea,scroll=True)
        right=W.QWidget(); layout=W.QVBoxLayout(right)
        layout.addWidget(W.QLabel("NODE PARAMETERS"))
        layout.addWidget(self.channel); layout.addWidget(self.log_frequency); layout.addWidget(self.auto_run)
        fields=W.QWidget(); self.fields=W.QFormLayout(fields); self.field_inputs={}
        scroll=W.QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(fields); scroll.setMinimumHeight(130); layout.addWidget(scroll)
        b=W.QPushButton("Apply fields"); b.clicked.connect(self.apply_fields); layout.addWidget(b)
        self.params=W.QPlainTextEdit(); self.params.setAccessibleName("Advanced JSON parameters"); self.params.setMaximumHeight(110)
        advanced=W.QGroupBox("Advanced JSON"); advanced.setCheckable(True); advanced.setChecked(False)
        al=W.QVBoxLayout(advanced); advanced_body=W.QWidget(); abl=W.QVBoxLayout(advanced_body); abl.setContentsMargins(0,0,0,0); abl.addWidget(self.params)
        b=W.QPushButton("Apply JSON"); b.clicked.connect(self.apply_params); abl.addWidget(b); al.addWidget(advanced_body)
        advanced_body.setVisible(False); advanced.toggled.connect(advanced_body.setVisible); layout.addWidget(advanced)
        layout.addWidget(W.QLabel("CONNECT TYPED PORTS")); self.src=W.QComboBox(); self.dst=W.QComboBox(); self.dst.currentTextChanged.connect(self.ports)
        self.port=W.QComboBox()
        for x in (self.src,self.dst,self.port): layout.addWidget(x)
        b=W.QPushButton("Connect source → input"); b.clicked.connect(self.connect_nodes); layout.addWidget(b)
        self.edges=W.QListWidget(); layout.addWidget(self.edges)
        b=W.QPushButton("Remove edge"); b.clicked.connect(self.remove_edge); layout.addWidget(b)
        b=W.QPushButton("Toggle selected output"); b.clicked.connect(self.toggle_output); layout.addWidget(b)
        self.inspector_dock=self.dock("Inspector",right,QtCore.Qt.DockWidgetArea.RightDockWidgetArea,scroll=True)
        bottom=W.QWidget(); bl=W.QVBoxLayout(bottom); self.log=W.QListWidget(); self.log.setMaximumHeight(70); bl.addWidget(self.log)
        self.history_dock=self.dock("Run history and diagnostics",bottom,QtCore.Qt.DockWidgetArea.BottomDockWidgetArea)
        self.history_dock.setMaximumHeight(105)
        self.setStyleSheet("QMainWindow,QWidget {background:#162235;color:#e5edf8} QPlainTextEdit,QListWidget,QComboBox {background:#0d1725;color:#e5edf8} QPushButton,QToolButton {padding:5px;} QDockWidget::title {background:#23364d;padding:5px;}")
        self.positions=dict(self.project.document.get("views",{}).get("positions",{}))
        self.refresh(); self.theme_plots()
        if self.settings.value("theme","dark")=="light": self.theme()
        state=self.settings.value("dock_state")
        if isinstance(state,QtCore.QByteArray): self.restoreState(state)
        for entry in self.settings.value("run_history",[],type=list): self.log.addItem(str(entry))
        self.statusBar().showMessage("CPU • offline • exact rational sample clocks")
    def dock(self,title,widget,area,scroll=False):
        d=W.QDockWidget(title,self); d.setObjectName(title)
        if scroll:
            scroll_area=W.QScrollArea(); scroll_area.setWidgetResizable(True); scroll_area.setFrameShape(W.QFrame.Shape.NoFrame)
            scroll_area.setWidget(widget); scroll_area.setAccessibleName(title+" scrollable controls")
            widget.layout().setSizeConstraint(W.QLayout.SizeConstraint.SetMinimumSize)
            d.setWidget(scroll_area)
        else: d.setWidget(widget)
        self.addDockWidget(area,d); return d
    def error(self,e): self.log.addItem(str(e)); self.statusBar().showMessage(str(e),10000)
    def confirm(self):
        return not self.dirty or W.QMessageBox.question(self,"Unsaved project","Discard unsaved edits?")==W.QMessageBox.StandardButton.Yes
    def change(self,p,remember=True):
        if remember: self.history.append(self.project); self.future.clear()
        self.project=p; self.positions=dict(p.document.get("views",{}).get("positions",{})); self.revision+=1; self.token+=1; self.stop.set()
        if self.pending is not None: self.pending.cancel()
        self.active_kind=None; self.dirty=True; self.refresh(); self.statusBar().showMessage("Project edited — previous output is stale")
        if self.auto_run.isChecked() and self.complete_graph(p): self.edit_timer.start()
    def undo(self):
        if self.history:
            self.future.append(self.project); self.change(self.history.pop(),False)
    def redo(self):
        if self.future:
            self.history.append(self.project); self.change(self.future.pop(),False)
    def new(self):
        if self.confirm():
            self.change(make("untitled","New experiment",[],[],[])); self.path=None; self.positions.clear(); self.refresh()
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
            if Path(path).exists() and path!=self.path and W.QMessageBox.question(self,"Replace project","Replace existing project file?")!=W.QMessageBox.StandardButton.Yes: return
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
        self.explanation.setText(EXPLANATIONS.get(d["project_id"],"Custom scientific signal graph.")); self.seed.setText(str(d["root_seed"]))
    def draw_graph(self,d):
        self.view.clear(); self.node_items={}; self.edge_items=[]
        for i,n in enumerate(d["nodes"]):
            id=n["id"]; x,y=self.positions.get(id,(200*(i%4),105*(i//4)))
            rect=GraphNode(id,x,y,self.select_graph,self.node_moved); rect.setPen(pg.mkPen("#4aa9d3",width=1.5)); rect.setBrush(pg.mkBrush("#24465e")); self.view.addItem(rect); self.node_items[id]=rect
            label=W.QGraphicsSimpleTextItem(id+"\n"+n["kind"]+("  ●" if id+".out" in d["outputs"] else ""),rect)
            label.setBrush(pg.mkBrush("#e8f4ff")); label.setPos(7,3); label.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
        for e in d["edges"]:
            a=e["source"].split(".")[0]; b=e["target"].split(".")[0]
            line=W.QGraphicsLineItem(); line.setPen(pg.mkPen("#4c94bc",width=2)); line.setZValue(-1); self.view.addItem(line); self.edge_items.append((a,b,line))
        self.update_edges(); self.view.autoRange(padding=.15)
    def select_graph(self,id):
        match=self.nodes.findItems(id,QtCore.Qt.MatchFlag.MatchExactly)
        if match: self.nodes.setCurrentItem(match[0])
    def node_moved(self,id,point):
        self.positions[id]=(point.x(),point.y()); self.update_edges()
        d=self.project.document; d.setdefault("views",{})["positions"]={k:list(v) for k,v in self.positions.items() if k in self.node_items}
        self.project=self.project.edited(d); self.dirty=True  # view-only change
    def update_edges(self):
        for a,b,line in self.edge_items:
            if a in self.node_items and b in self.node_items:
                x=self.node_items[a].pos(); y=self.node_items[b].pos()
                line.setLine(x.x()+145,x.y()+24,y.x(),y.y()+24)
    def selected(self):
        return self.nodes.currentItem().text() if self.nodes.currentItem() else ""
    def inspect_node(self,id):
        n=next((x for x in self.project.document["nodes"] if x["id"]==id),None)
        self.params.setPlainText(json.dumps(n["params"],indent=2) if n else "")
        while self.fields.rowCount(): self.fields.removeRow(0)
        self.field_inputs={}
        if not n: return
        import inspect
        signature=inspect.signature(REGISTRY[n["kind"]][3])
        excluded=REGISTRY[n["kind"]][4]
        values={k:v.default for k,v in signature.parameters.items() if k not in excluded and v.default is not inspect.Parameter.empty}
        values.update(n["params"])
        categories={"mode":["real","complex","sine","causal","zero_phase","amplitude","density","power","raw"],"window":["boxcar","hann","hamming","blackman"],"sides":["auto","one","two"],"detrend":["none","constant","linear"],"family":["butter","cheby1","cheby2","ellip"],"btype":["lowpass","highpass","bandpass","bandstop"],"scheme":["bpsk","qpsk"],"initial":["zero","steady"],"distribution":["normal","uniform"]}
        for k,v in values.items():
            label=k.replace("_"," ")
            if k.endswith("_hz") or k in ("fc","f0","f1","deviation"): label+=" [Hz]"
            if k=="phase_rad": label+=" [rad]"
            if isinstance(v,bool):
                w=W.QCheckBox(); w.setChecked(v); typ="bool"
            elif isinstance(v,str) and k in categories:
                w=W.QComboBox(); w.addItems(list(dict.fromkeys([v,*categories[k]]))); w.setCurrentText(v); typ="choice"
            else:
                w=W.QLineEdit(v if isinstance(v,str) else json.dumps(v)); typ="text" if isinstance(v,str) else "json"
            w.setAccessibleName(label); self.fields.addRow(label,w); self.field_inputs[k]=(w,typ)
    def apply_fields(self):
        try:
            from .project import strict_json
            values={}
            for k,(w,t) in self.field_inputs.items():
                values[k]=w.isChecked() if t=="bool" else w.currentText() if t=="choice" else w.text() if t=="text" else strict_json(w.text().encode())
            self.params.setPlainText(json.dumps(values)); self.apply_params()
        except Exception as e: self.error(e)
    def complete_graph(self,p):
        d=p.document
        required={n["id"]+"."+port for n in d["nodes"] for port in REGISTRY[n["kind"]][0]}
        return bool(d["outputs"]) and required=={e["target"] for e in d["edges"]}
    def apply_params(self):
        try:
            from .project import strict_json
            d=self.project.document; n=next(n for n in d["nodes"] if n["id"]==self.selected()); n["params"]=strict_json(self.params.toPlainText().encode()); p=self.project.edited(d)
            if self.complete_graph(p): Engine().validate(p)
            self.change(p)
        except Exception as e: self.error(e)
    def ports(self,id):
        self.port.clear()
        n=next((n for n in self.project.document["nodes"] if n["id"]==id),None)
        if n: self.port.addItems(list(REGISTRY[n["kind"]][0]))
    def add_node(self):
        d=self.project.document; kind=self.palette.currentText(); i=1
        if kind not in REGISTRY or kind=="samples": return self.error("Select a registered node type")
        while any(n["id"]==f"{kind}_{i}" for n in d["nodes"]): i+=1
        import inspect
        sig=REGISTRY[kind][3]; excluded=REGISTRY[kind][4]
        defaults={"n":8000,"frequency_hz":440,"f0":100,"f1":1000,"taps":101,"cutoff_hz":1000,"fs":8000,"family":"butter","order":4,"btype":"lowpass","q":30,"up":1,"down":2,"fc":1000,"deviation":100,"samples":17,"coefficients":[.25,.5,.25],"scale":1.}
        params={k:(defaults.get(k,0) if v.default is inspect.Parameter.empty else v.default) for k,v in inspect.signature(sig).parameters.items() if k not in excluded}
        if "clock" in excluded: params["fs"]={"num":8000,"den":1}
        if kind=="manual_sos": params["coefficients"]=[[.5,0,0,1,-.5,0]]
        d["nodes"].append({"id":f"{kind}_{i}","kind":kind,"params":params})
        if not d["outputs"]: d["outputs"]=[f"{kind}_{i}.out"]
        self.change(self.project.edited(d)); self.select_graph(f"{kind}_{i}")
    def apply_seed(self):
        try:
            d=self.project.document; value=int(self.seed.text())
            if value!=d["root_seed"]: d["root_seed"]=value; self.change(self.project.edited(d))
        except Exception as e: self.error(e)
    def copy_nodes(self):
        ids={x.text() for x in self.nodes.selectedItems()}
        if not ids and self.selected(): ids={self.selected()}
        d=self.project.document
        self.copy_buffer=([n for n in d["nodes"] if n["id"] in ids and n["kind"]!="samples"],[e for e in d["edges"] if e["source"].split(".")[0] in ids and e["target"].split(".")[0] in ids])
    def paste_nodes(self):
        if not self.copy_buffer: return
        from copy import deepcopy
        source,edges=deepcopy(self.copy_buffer); d=self.project.document; ids={n["id"] for n in d["nodes"]}; mapping={}
        for n in source:
            old=n["id"]; i=1
            while f"{old[:50]}_copy{i}" in ids: i+=1
            new=f"{old[:50]}_copy{i}"; ids.add(new); mapping[old]=new; n["id"]=new; d["nodes"].append(n)
        for e in edges:
            a,ap=e["source"].split("."); b,bp=e["target"].split(".")
            if a in mapping and b in mapping: d["edges"].append({"source":mapping[a]+"."+ap,"target":mapping[b]+"."+bp})
        if not d["outputs"] and mapping: d["outputs"]=[next(iter(mapping.values()))+".out"]
        try: self.change(self.project.edited(d))
        except Exception as e: self.error(e)
    def duplicate_node(self):
        d=self.project.document; src=next((x for x in d["nodes"] if x["id"]==self.selected()),None)
        if src is None: return
        ids={n["id"] for n in d["nodes"]}; i=1
        while f"{src['id'][:52]}_copy{i}" in ids: i+=1
        new={**src,"id":f"{src['id'][:52]}_copy{i}"}
        d["nodes"].append(new); self.change(self.project.edited(d)); self.select_graph(new["id"])
    def delete_node(self):
        d=self.project.document; id=self.selected()
        if not id: return
        d["nodes"]=[n for n in d["nodes"] if n["id"]!=id]
        d["edges"]=[e for e in d["edges"] if all(not e[k].startswith(id+".") for k in ("source","target"))]
        d["outputs"]=[o for o in d["outputs"] if o!=id+".out"] or ([d["nodes"][0]["id"]+".out"] if d["nodes"] else [])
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
            candidate=self.project.edited(d)
            if self.complete_graph(candidate): Engine().validate(candidate)
            self.change(candidate)
        except Exception as e: self.error(e)
    def remove_edge(self):
        row=self.edges.currentRow()
        if row>=0:
            d=self.project.document; d["edges"].pop(row); self.change(self.project.edited(d))
    def toggle_output(self):
        if not self.selected(): return
        d=self.project.document; o=self.selected()+".out"
        if o in d["outputs"]:
            if len(d["outputs"])==1: return self.error("At least one output required")
            d["outputs"].remove(o)
        else: d["outputs"].append(o)
        self.change(self.project.edited(d))
    def run(self):
        self.edit_timer.stop(); self.stop.set()
        if self.pending is not None: self.pending.cancel()
        self.stop=threading.Event(); stop=self.stop; self.token+=1; token=self.token; p=self.project; self.active_kind="Run"
        self.progressbar.setValue(0)
        def work():
            try: result=Engine().run(p,stop.is_set,lambda a,b:self.bridge.progress.emit(token,a,b)); self.bridge.completed.emit(token,result,None)
            except Exception as e: self.bridge.completed.emit(token,None,str(e))
        self.pending=self.executor.submit(work); self.statusBar().showMessage("Running CPU experiment…")
    def progress(self,token,a,b):
        if token==self.token: self.progressbar.setValue(round(100*a/b))
    def cancel(self):
        self.edit_timer.stop(); self.stop.set()
        if self.active_kind=="Sweep" and self.pending is not None and not self.pending.cancel():
            self.statusBar().showMessage("Cancelling sweep — completed points will be retained")
            return
        self.token+=1; self.active_kind=None; self.progressbar.setValue(0)
        if self.pending is not None: self.pending.cancel()
        self.statusBar().showMessage("Cancelled — last completed result retained")
    def finished(self,token,result,error):
        if token!=self.token: return
        self.active_kind=None
        if error: self.progressbar.setValue(0); self.error(error); return
        self.run_result=result; self.run_revision=self.revision; self.progressbar.setValue(100); self.log.addItem("Completed "+result.run_id[:16]); self.settings.setValue("run_history",[self.log.item(i).text() for i in range(max(0,self.log.count()-50),self.log.count())])
        self.comparison_select.clear(); self.comparison_select.addItems([k for k,v in result.outputs.items() if isinstance(v,Spectrum)])
        try:
            self.update_extra_instruments(); self.render(); self.tabs.setCurrentWidget(self.plot_scroll)
        except Exception as exc:
            self.error("Numerical run complete; instrument rendering failed: "+str(exc)); return
        self.statusBar().showMessage("Completed "+result.run_id[:16]+" — CPU snapshot")
    def redisplay(self,*args):
        if self.run_result is not None: self.render(); self.draw_comparison(); self.phasor_reset()
    def link_cursor(self,plot,position):
        cur=pg.InfiniteLine(pos=position,movable=True,pen="#f6b95d"); plot.addItem(cur); self.cursors.append(cur)
        def sync(line):
            for other in self.cursors:
                if other is not line:
                    blocker=QtCore.QSignalBlocker(other); other.setValue(line.value()); del blocker
        cur.sigPositionChanged.connect(sync); return cur
    def plot_waveform(self,p,time,values,pen,name):
        x,y=minmax(time,values); curve=p.plot(x,y,pen=pen,name=name)
        timer=QtCore.QTimer(p); timer.setSingleShot(True); timer.setInterval(40)
        self.waveform_timers.append(timer)
        view=p.getViewBox(); last=[None]
        def update():
            lo,hi=view.viewRange()[0]
            x,y,l,r=viewport_envelope(time,values,lo,hi)
            state=(l,r)
            if state==last[0]: return
            last[0]=state
            curve.setData(x,y,symbol="o" if r-l<=300 else None,symbolSize=3)
        timer.timeout.connect(update)
        view.sigXRangeChanged.connect(lambda *_:timer.start())
    def render(self):
        for timer in self.waveform_timers:
            timer.stop()
        self.waveform_timers=[]
        self.cursors=[]; self.plots.clear(); lines=[]; i=0
        colors=["#46c7e9","#f6b95d","#b8a5ee","#65caa3"] if self.dark else ["#00769c","#a95b00","#7440b0","#187d5d"]
        for k,v in self.run_result.outputs.items():
            if isinstance(v,FilterSpec):
                from .core.filters import impulse_step
                n=min(32768,max(1024,2*len(v.coefficients)))
                data=impulse_step(v,n); p=self.plots.addPlot(row=i,col=0,title=k+" impulse / step"); i+=1; p.addLegend()
                p.plot(data["time_s"],data["impulse"][0],pen=colors[0],name="Impulse")
                p.plot(data["time_s"],data["step"][0],pen=colors[1],name="Step")
                p.setLabel("bottom","Time",units="s"); p.setLabel("left","Normalized response")
                lines.append(f"{k}: {v.label}, delay {v.delay_samples} samples, max pole radius {v.max_pole_radius:.8g}"); continue
            p=self.plots.addPlot(row=i,col=0,title=k); i+=1; p.showGrid(x=True,y=True,alpha=.2)
            if isinstance(v,Signal):
                p.setLabel("bottom","Time",units="s"); p.setLabel("left",", ".join(v.units))
                time=v.time; p.addLegend()
                for j,a in enumerate(v.data):
                    if self.channel.currentIndex() not in (0,j+1): continue
                    self.plot_waveform(p,time,a.real,pg.mkPen(colors[j%4],width=1.5),v.channels[j])
                    if np.iscomplexobj(a): self.plot_waveform(p,time,a.imag,pg.mkPen(colors[(j+1)%4],style=QtCore.Qt.PenStyle.DashLine),v.channels[j]+" Q")
                if v.metadata.get("generator")=="tone" and v.metadata.get("allow_alias") and abs(v.metadata["frequency_hz"])>float(v.clock.rate)/2:
                    f=v.metadata["frequency_hz"]; t=np.linspace(0,min(float(v.duration),5/abs(f)),1000); ref=v.metadata["peak_amplitude"]*np.cos(2*np.pi*f*t+v.metadata["phase_rad"])
                    if v.metadata["mode"]=="sine": ref=v.metadata["peak_amplitude"]*np.sin(2*np.pi*f*t+v.metadata["phase_rad"])
                    p.addLegend(); p.plot(t+float(v.clock.t0),ref,pen=pg.mkPen("#f6b95d",style=QtCore.Qt.PenStyle.DashLine),name="Analytical reference"); p.plot(v.time[v.time<=t[-1]+float(v.clock.t0)],v.data[0,v.time<=t[-1]+float(v.clock.t0)].real,pen=None,symbol="o",symbolSize=5,name="Samples")
                cur=self.link_cursor(p,v.time[0])
                def read_cursor(line,s=v,name=k):
                    n=int(np.clip(round((line.value()-float(s.clock.t0))*float(s.clock.rate)),0,s.n-1)); self.statusBar().showMessage(f"{name} sample {n}: {s.data[:,n]}")
                cur.sigPositionChanged.connect(read_cursor)
                delta=pg.InfiniteLine(pos=v.time[min(v.n-1,max(1,v.n//10))],movable=True,pen=pg.mkPen("#65caa3",style=QtCore.Qt.PenStyle.DashLine)); p.addItem(delta)
                def read_delta(line,s=v,a=cur,name=k):
                    i0=int(np.clip(round((a.value()-float(s.clock.t0))*float(s.clock.rate)),0,s.n-1))
                    i1=int(np.clip(round((line.value()-float(s.clock.t0))*float(s.clock.rate)),0,s.n-1))
                    self.statusBar().showMessage(f"{name} Δn={i1-i0}; Δt={(i1-i0)/float(s.clock.rate):.9g} s; Δy={s.data[:,i1]-s.data[:,i0]}")
                delta.sigPositionChanged.connect(read_delta); lines.append(f"{k}: fs={v.clock.rate} Hz, N={v.n}, RMS={metrics(v)['rms']}")
            elif isinstance(v,Spectrum):
                p.setLabel("bottom","Frequency",units="Hz"); p.setLabel("left",", ".join(v.units))
                order=np.argsort(v.frequency_hz)
                vals=decibels(v,self.reference.value()) if self.db.isChecked() else v.values
                if self.db.isChecked(): p.setLabel("left",f"{v.scale} dB re {self.reference.value():g}")
                if self.log_frequency.isChecked(): order=order[v.frequency_hz[order]>0]; p.setLogMode(x=True,y=False)
                for j,a in enumerate(vals):
                    if self.channel.currentIndex() not in (0,j+1) or not len(order): continue
                    p.plot(v.frequency_hz[order],a[order],pen=colors[j%4]); kmax=order[int(np.argmax(v.values[j,order]))]; p.plot([v.frequency_hz[kmax]],[a[kmax]],pen=None,symbol="o",symbolSize=8,symbolBrush=colors[j%4])
                if self.log_frequency.isChecked(): lines.append(f"{k}: log frequency excludes DC and negative bins; linear data unchanged")
                if v.complex_coefficients is not None and not np.iscomplexobj(v.values):
                    phase=self.plots.addPlot(row=i,col=0,title=k+" phase (relative display floor)"); i+=1
                    phase.setLabel("bottom","Frequency",units="Hz"); phase.setLabel("left","Phase",units="rad")
                    if self.log_frequency.isChecked(): phase.setLogMode(x=True,y=False)
                    for j,a in enumerate(v.phase):
                        if self.channel.currentIndex() not in (0,j+1): continue
                        coeff=abs(v.complex_coefficients[j]); threshold=float(coeff.max())*1e-12
                        shown=np.ma.array(a,mask=np.ma.getmaskarray(a)|(coeff<=threshold))
                        phase.plot(v.frequency_hz[order],shown.filled(np.nan)[order],pen=colors[j%4],connect="finite",symbol="o",symbolSize=3)
                    lines.append(f"{k}: phase display hides bins ≤ 1e-12 of channel maximum; raw coefficients unchanged")
                lines.append(f"{k}: {v.scale}; bin={v.metadata['bin_hz']:.6g} Hz; ENBW={v.metadata['enbw_hz']} Hz")
            elif isinstance(v,TimeFrequency):
                p.setLabel("bottom","Time",units="s"); p.setLabel("left","Frequency",units="Hz")
                image=pg.ImageItem(axisOrder="row-major"); image.setImage(10*np.log10(np.maximum(v.power[0],1e-16)),autoLevels=False,levels=(-100,0)); image.setLookupTable(pg.colormap.get("viridis").getLookupTable())
                dt=v.frame_metadata["hop"]/float(v.original.clock.rate); df=float(v.original.clock.rate)/v.frame_metadata["nfft"]
                image.setRect(QtCore.QRectF(v.time_s[0]-dt/2,v.frequency_hz[0]-df/2,len(v.time_s)*dt,len(v.frequency_hz)*df)); p.addItem(image); cur=self.link_cursor(p,float(v.original.clock.t0))
                def frame_cursor(line,t=v,name=k):
                    j=int(np.argmin(abs(t.time_s-line.value()))); self.statusBar().showMessage(f"{name} frame {j} at {t.time_s[j]:.9g} s; "+("interior" if t.valid_mask[j] else "padded"))
                cur.sigPositionChanged.connect(frame_cursor)
                p.addColorBar(image,values=(-100,0),colorMap=pg.colormap.get("viridis"),label="PSD dB re 1 unit²/Hz",interactive=False)
                from .core.timefreq import ridge
                rr=ridge(v); p.plot(rr["time_s"],rr["frequency_hz"].filled(np.nan),pen=pg.mkPen("#ffcc66",width=1.5),connect="finite")
                lines.append(f"{k}: PSD dB re 1 unit²/Hz, display -100…0 dB; padded frames {int((~v.valid_mask).sum())}")
            elif isinstance(v,dict) and "sample_indices" in v:
                p.plot(v["sample_indices"],v["values"][0].real,pen=colors[0]); p.setLabel("bottom","Full convolution index")
            elif isinstance(v,dict) and "received" in v:
                z=v["received"]; p.plot(z.real,z.imag,pen=None,symbol="o",symbolSize=3,symbolBrush=colors[0]); ideal=np.unique(v["reference"]); p.plot(ideal.real,ideal.imag,pen=None,symbol="+",symbolSize=13,symbolPen=colors[1]); p.addItem(pg.InfiniteLine(0,angle=90,pen="#8595a6")); p.addItem(pg.InfiniteLine(0,angle=0,pen="#8595a6")); p.setAspectLocked(True); p.setLabel("bottom","I"); p.setLabel("left","Q"); lines.append(f"{k}: BER={v['ber']:.6g}, EVM={v['evm']:.6g}, bits={v['bits']}")
            elif isinstance(v,dict) and "response" in v:
                p.plot(v["frequency_hz"],20*np.log10(np.maximum(abs(v["response"]),1e-8)),pen=colors[1]); p.setLabel("bottom","Frequency",units="Hz"); p.setLabel("left","Magnitude",units="dB")
                z=self.plots.addPlot(row=i,col=0,title="Pole plane"); i+=1; theta=np.linspace(0,2*np.pi,300); z.plot(np.cos(theta),np.sin(theta),pen="#8aa0b7"); poles=v["poles"]; z.plot(poles.real,poles.imag,pen=None,symbol="x",symbolBrush=colors[1]); zeros=v["zeros"]
                if zeros is not None: z.plot(zeros.real,zeros.imag,pen=None,symbol="o",symbolBrush=None,symbolPen=colors[0])
                z.setAspectLocked(True)
                phase=self.plots.addPlot(row=i,col=0,title="Filter phase and group delay"); i+=1
                phase.plot(v["frequency_hz"],v["phase"].filled(np.nan),pen=colors[0],connect="finite"); phase.setLabel("bottom","Frequency",units="Hz"); phase.setLabel("left","Phase",units="rad")
                delay=self.plots.addPlot(row=i,col=0,title="Group delay"); i+=1
                delay.plot(v["frequency_hz"],v["group_delay_samples"].filled(np.nan),pen=colors[2],connect="finite"); delay.setLabel("bottom","Frequency",units="Hz"); delay.setLabel("left","Delay",units="samples")
            elif isinstance(v,tuple):
                p.plot(v[0],abs(v[1][0]),pen=colors[0]); p.setLabel("bottom","Lag",units="samples")
            elif isinstance(v,np.ndarray): p.plot(np.asarray(v[0]).real,pen=colors[0])
            else: lines.append(f"{k}: {v}")
        self.plots.setMinimumHeight(max(400,i*220))
        self.style_axes()
        self.detail.setPlainText("\n".join(lines)+f"\n\nRun ID: {self.run_result.run_id}\n\n"+json.dumps(measurements(self.run_result),indent=2))
    def update_extra_instruments(self):
        self.phasor_timer.stop()
        self.phasor_signals={k:v for k,v in self.run_result.outputs.items() if isinstance(v,Signal) and np.iscomplexobj(v.data)}
        self.phasor_select.clear(); self.phasor_select.addItems(list(self.phasor_signals)); self.phasor_reset()
        keys=[k for k,v in self.run_result.outputs.items() if isinstance(v,FilterSpec)]
        for w in (self.filter_a,self.filter_b): w.clear(); w.addItems(keys)
        self.draw_filters()
    def phasor_reset(self,*args):
        if not hasattr(self,"phasor_slider"): return
        s=self.phasor_signals.get(self.phasor_select.currentText())
        j=max(0,self.channel.currentIndex()-1)
        self.phasor_bound=max(float(np.max(abs(s.data[min(j,s.data.shape[0]-1)]))),1e-12) if s is not None else 1.
        self.phasor_slider.setRange(0,s.n-1 if s is not None else 0); self.phasor_slider.setValue(0); self.draw_phasor()
    def draw_phasor(self,*args):
        if not hasattr(self,"phasor_plot"): return
        self.phasor_plot.clear(); s=self.phasor_signals.get(self.phasor_select.currentText())
        if s is None: return
        i=self.phasor_slider.value(); j=min(max(0,self.channel.currentIndex()-1),s.data.shape[0]-1); z=s.data[j,i]; bound=self.phasor_bound
        self.phasor_plot.setXRange(-bound,bound); self.phasor_plot.setYRange(-bound,bound)
        self.phasor_plot.plot([0,z.real],[0,z.imag],pen=pg.mkPen("#f6b95d",width=3),symbol="o")
        self.phasor_label.setText(f"Sample {i}, t={float(s.clock.t0+i/s.clock.rate):.8g} s, I={z.real:.6g}, Q={z.imag:.6g}; display playback is time-scaled")
    def toggle_phasor(self):
        if self.phasor_timer.isActive(): self.phasor_timer.stop()
        elif self.phasor_signals: self.phasor_timer.start()
    def advance_phasor(self):
        self.phasor_slider.setValue((self.phasor_slider.value()+1)%(self.phasor_slider.maximum()+1))
    def pin_filter(self):
        if self.run_result: self.pinned_filter=self.run_result.outputs.get(self.filter_a.currentText()); self.draw_filters()
    def draw_filters(self,*args):
        if not self.run_result: return
        self.filter_plot.clear(); a=self.pinned_filter or self.run_result.outputs.get(self.filter_a.currentText()); b=self.run_result.outputs.get(self.filter_b.currentText())
        if not isinstance(a,FilterSpec) or not isinstance(b,FilterSpec): return
        from .core.filters import compare_filters
        try:
            data=compare_filters(a,b,mode=self.filter_mode.currentText())
            for key,color in (("first","#f6b95d"),("second","#46a8d3")): self.filter_plot.plot(data["frequency_hz"],20*np.log10(np.maximum(abs(data[key]),1e-8)),pen=color)
            self.filter_plot.setLabel("bottom","Frequency",units="Hz"); self.filter_plot.setLabel("left","Magnitude",units="dB"); self.filter_label.setText(f"{a.label} (amber) vs {b.label} (blue); {data['mode']}; fs={a.fs}")
        except Exception as e: self.filter_label.setText(str(e))
    def import_samples(self):
        if not self.confirm(): return
        path,_=W.QFileDialog.getOpenFileName(self,"Import sampled data","","Signal files (*.wav *.csv *.npy *.npz)")
        if not path: return
        try:
            from .export import read_wav,read_csv,load_signal,read_npy
            from .core.types import Clock,rational
            ext=Path(path).suffix.lower()
            if ext==".wav":
                mode,ok=W.QInputDialog.getItem(self,"PCM interpretation","Scale",["Normalized full-scale","Raw counts"],editable=False)
                if not ok: return
                sig=read_wav(path,normalized=mode=="Normalized full-scale")
            elif ext==".npy":
                rate=None
                if not Path(path+".json").exists():
                    value,ok=W.QInputDialog.getText(self,"Sampling clock","Sample rate in Hz (integer, decimal or fraction)")
                    if not ok: return
                    f=rational(value); rate=Clock(f.numerator,f.denominator)
                sig=read_npy(path,rate)
            else: sig={".csv":read_csv,".npz":load_signal}[ext](path)
            self.change(Project.from_signal(sig,Path(path).stem)); self.path=None
        except Exception as e: self.error(e)
    def pin_spectrum(self):
        if self.run_result is None: return self.error("Run a project first")
        key=self.comparison_select.currentText()
        v=self.run_result.outputs.get(key)
        if not isinstance(v,Spectrum): return self.error("Select a spectrum")
        if v.values.nbytes+v.frequency_hz.nbytes>64*2**20: return self.error("Comparison baseline exceeds 64 MiB")
        self.baseline=(key,v,self.run_result.run_id); self.draw_comparison()
    def draw_comparison(self,*args):
        if not hasattr(self,"comparison_plot"): return
        self.comparison_plot.clear()
        if self.baseline is None or self.run_result is None: return
        key,base,rid=self.baseline; current=self.run_result.outputs.get(self.comparison_select.currentText())
        if not isinstance(current,Spectrum): return
        if current.scale!=base.scale or current.units!=base.units or not np.array_equal(current.frequency_hz,base.frequency_hz):
            self.comparison_status.setText("Incompatible scale, units or bin grid. Explicit alignment required."); return
        order=np.argsort(base.frequency_hz)
        old=decibels(base,self.reference.value()) if self.db.isChecked() else base.values
        new=decibels(current,self.reference.value()) if self.db.isChecked() else current.values
        self.comparison_plot.plot(base.frequency_hz[order],old[0,order],pen=pg.mkPen("#f6b95d",style=QtCore.Qt.PenStyle.DashLine,width=2))
        self.comparison_plot.plot(current.frequency_hz[order],new[0,order],pen=pg.mkPen("#46a8d3",width=2))
        self.comparison_plot.setLabel("bottom","Frequency",units="Hz")
        self.comparison_plot.setLabel("left",f"{current.scale} dB re {self.reference.value():g}" if self.db.isChecked() else current.units[0])
        self.comparison_status.setText(f"Baseline {key} {rid[:12]} (dashed); current {self.run_result.run_id[:12]} (solid). Channel 1, common grid/reference.")
    def start_auxiliary(self,kind,fn):
        self.stop.set()
        if self.pending is not None: self.pending.cancel()
        self.stop=threading.Event(); stop=self.stop; self.token+=1; token=self.token; self.active_kind=kind
        def work():
            try: self.bridge.auxiliary.emit(token,kind,fn(stop.is_set),None)
            except Exception as e: self.bridge.auxiliary.emit(token,kind,None,str(e))
        self.pending=self.executor.submit(work); self.statusBar().showMessage(kind+" running…")
    def start_sweep(self):
        try:
            values=json.loads("["+self.sweep_values.text()+"]")
            if not 1<=len(values)<=32 or any(type(v) not in (int,float) or not np.isfinite(v) for v in values): raise ValidationError("Enter 1–32 finite numeric values")
            param=self.sweep_param.text(); p=self.project; selected_output=self.sweep_output.text().strip(); selected_metric=self.sweep_metric.currentText(); hz=self.sweep_hz.value()
            def compute(cancel):
                rows=[]
                from .core.types import Cancelled
                try:
                    for v,run,error in iter_sweep(p,param,values,cancel):
                        metric=None; label=""
                        if run:
                            choices=[(k,v) for k,v in run.outputs.items() if not selected_output or k==selected_output]
                            for key,item in choices:
                                if isinstance(item,Spectrum) and selected_metric in ("Auto","Peak","At frequency"):
                                    if selected_metric=="At frequency":
                                        j=int(np.argmin(abs(item.frequency_hz-hz)))
                                        if abs(item.frequency_hz[j]-hz)>item.metadata["bin_hz"]/2: continue
                                        metric=float(item.values[0,j]); label=f"{key} bin {item.frequency_hz[j]:g} Hz ({item.scale})"
                                    else: metric=float(np.max(item.values)); label=key+" peak ("+item.scale+")"
                                    break
                                if isinstance(item,dict) and "ber" in item and selected_metric in ("Auto","BER"): metric=item["ber"]; label=key+" BER"; break
                            if metric is None and selected_metric in ("Auto","RMS","Peak"):
                                for key,item in choices:
                                    if isinstance(item,Signal):
                                        metric=float(np.max(abs(item.data))) if selected_metric=="Peak" else float(np.sqrt(np.mean(abs(item.data)**2))); label=key+" "+("peak" if selected_metric=="Peak" else "RMS"); break
                            if metric is None: error="selected measurement unavailable"
                        rows.append((v,error,label,metric))
                except Cancelled: return {"status":"cancelled","rows":rows}
                return {"status":"partial" if any(e for _,e,_,_ in rows) else "complete","rows":rows}
            self.start_auxiliary("Sweep",compute)
        except Exception as e: self.error(e)
    def auxiliary_finished(self,token,kind,result,error):
        if token!=self.token: return
        if error: self.error(error); return
        self.active_kind=None
        self.statusBar().showMessage(kind+" "+(result["status"] if kind=="Sweep" else "complete"))
        if kind=="Sweep":
            result=result["rows"]; self.sweep_rows=result; self.sweep_table.setRowCount(len(result)); self.sweep_plot.clear()
            for i,(v,e,label,m) in enumerate(result):
                for j,value in enumerate([v,e or "complete",label,"" if m is None else f"{m:.8g}"]):
                    self.sweep_table.setItem(i,j,W.QTableWidgetItem(str(value)))
            good=[(v,m) for v,e,label,m in result if m is not None]
            if good: self.sweep_plot.plot([v for v,m in good],[m for v,m in good],symbol="o",pen="#46a8d3")
        else: self.log.addItem(kind+" "+str(result))
    def movie(self):
        if self.run_result is None: return self.error("Run a project first")
        if self.run_revision!=self.revision and W.QMessageBox.question(self,"Stale result","Render last completed revision?")!=W.QMessageBox.StandardButton.Yes: return
        path,_=W.QFileDialog.getSaveFileName(self,"Export scientific film","","MP4 (*.mp4)")
        if not path: return
        if not path.lower().endswith(".mp4"): path+=".mp4"
        from .export import render_movie
        run=self.run_result
        scene="chirp" if any(isinstance(v,TimeFrequency) for v in run.outputs.values()) else "filter" if any(isinstance(v,dict) and "response" in v for v in run.outputs.values()) else "waveform"
        self.start_auxiliary("Movie",lambda cancel:render_movie(run,path,scene=scene,cancel=cancel))
    def style_axes(self):
        fg="#b9c9d8" if self.dark else "#334155"
        plots=[p for p in self.plots.ci.items if isinstance(p,pg.PlotItem)]
        plots.extend(w.getPlotItem() for w in (self.comparison_plot,self.sweep_plot,self.phasor_plot,self.filter_plot))
        for p in plots:
            for name in ("bottom","left"):
                axis=p.getAxis(name); axis.setPen(fg); axis.setTextPen(fg)
    def theme_plots(self):
        bg="#111c2c" if self.dark else "#f4f7fb"
        for widget in (self.graph,self.plots,self.comparison_plot,self.sweep_plot,self.phasor_plot,self.filter_plot): widget.setBackground(bg)
        self.style_axes()
    def export(self):
        if self.run_result is None: return self.error("Run a project first")
        if self.run_revision!=self.revision and W.QMessageBox.question(self,"Stale result","Export last completed revision, not current project?")!=W.QMessageBox.StandardButton.Yes: return
        path,_=W.QFileDialog.getSaveFileName(self,"New export directory")
        if path:
            run=self.run_result
            self.start_auxiliary("Export",lambda cancel:str(run.export(path,("npz","csv","svg","png"),cancel=cancel)))
    def theme(self):
        self.dark=not self.dark; self.settings.setValue("theme","dark" if self.dark else "light"); self.setStyleSheet("QWidget {background:#162235;color:#e5edf8}" if self.dark else "")
        self.theme_plots()
        if self.run_result is not None: self.render(); self.draw_comparison(); self.draw_filters(); self.draw_phasor()
    def closeEvent(self,event):
        self.edit_timer.stop(); self.phasor_timer.stop()
        for timer in self.waveform_timers: timer.stop()
        if not self.closing:
            if not self.confirm(): event.ignore(); return
            self.closing=True; self.stop.set(); self.token+=1
            if self.pending is not None: self.pending.cancel()
        if self.pending is not None and not self.pending.done():
            event.ignore(); QtCore.QTimer.singleShot(50,self.close); return
        self.settings.setValue("dock_state",self.saveState()); self.executor.shutdown(wait=True,cancel_futures=True); event.accept()

def launch(project=None):
    app=W.QApplication.instance() or W.QApplication([])
    pg.setConfigOptions(antialias=True,useOpenGL=False)
    w=Studio(Project.load(project) if project else None); w.show()
    return app.exec()
