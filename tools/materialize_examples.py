from pathlib import Path
from aethersignal.experiments import catalog
def main():
    root=Path("examples/generated"); root.mkdir(parents=True,exist_ok=True)
    for id,project in catalog().items(): project.save(root/(id+".asig"),overwrite=True)
if __name__=="__main__": main()
