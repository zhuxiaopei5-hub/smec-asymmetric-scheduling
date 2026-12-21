"""Fixed-mode regression, online switch and timeout logic, deterministic replay."""
from pathlib import Path
import csv,subprocess,sys
from .replay import audit
from .run import directory
def ask(inp,mode,seed=100):
    return subprocess.run([str(binary),str(seed),str(mode)],input=inp,text=True,capture_output=True,check=True).stdout
if __name__=='__main__':
    binary=Path(sys.argv[1]).resolve()
    source=Path(sys.argv[2])
    old=Path(sys.argv[3])
    gains=[-80,-84,-86,-84,-82,-110,-80,-80]
    x=''.join(f'{g} 50\n' for g in gains)
    a=ask(x,0)
    modes=[int(r.split()[4]) for r in a.splitlines()]
    assert modes==[2,7,7,2,2,7,2,7],(a,modes)
    b=ask(x.splitlines()[0]+'\n-110 80\n',0).splitlines()
    assert b[0]==a.splitlines()[0] and int(b[1].split()[4])==modes[1]
    print('Switch, hysteresis, timeout and no-current-gain checks passed',flush=True)
    for r in [1,5]:
        with (source/f'R{r}_x1.csv').open(encoding='utf-8-sig') as f:
            raw=''.join(f"{row['gain_db']} {row['distance_m']}\n" for row in csv.DictReader(f))
        for m in [2,7]:
            new=ask(raw,m)
            ref=(old/directory(r,1.,m)/'100.txt').read_text()
            assert [' '.join(l.split()[:4]) for l in new.splitlines()]==ref.splitlines()
            print('Matched fixed trace',r,m,flush=True)
        assert ask(raw,0,120)==(source/directory(r,1.,0)/'120.txt').read_text()
        print('Matched online replay',r,flush=True)
