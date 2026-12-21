from pathlib import Path
import sys,csv
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
out=Path(sys.argv[1])
def data(name):
    with (out/name).open(encoding='utf-8-sig') as f:
        return [r for r in csv.DictReader(f) if float(r['speed'])==1 and r['fixed']=='8']
means={(int(r['mcs']),r['group']):r for r in data('averages.csv') if r['arm']=='E'}
paired={(r['comparison'],r['group']):r for r in data('paired.csv') if r['mcs']=='7'}
plt.rcParams.update({'font.sans-serif':['Noto Sans CJK SC','Noto Sans CJK JP','DejaVu Sans'],
                     'font.size':11,'axes.unicode_minus':False,
                     'text.color':'#172F48','axes.labelcolor':'#172F48',
                     'xtick.color':'#384C62','ytick.color':'#172F48'})
fig,(ax,bx)=plt.subplots(1,2,figsize=(12.6,5.8),gridspec_kw={'width_ratios':[1.25,1]})
fig.subplots_adjust(left=.076,right=.966,bottom=.23,top=.694,wspace=.24)
fig.text(.035,.9,'宝安六路线回放   |   联合方法领先历史基线，和仅用可用核数的结果接近',fontsize=18,weight='bold')
fig.text(.035,.823,'SUMO 车辆轨迹与 Sionna 信道增益  ·  ns-3 Wi-Fi 双向探测  ·  原速  ·  每条路线 3 档负载、20 个测试种子',color='#405974',fontsize=12)
names=['R'+str(i) for i in range(1,7)]
y=np.arange(5,-1,-1)
for j,(key,label,color) in enumerate([('E-A','相对历史基线','#087C72'),('E-B','相对仅用核数','#C36132')]):
    obs=[paired[key,g] for g in names]
    pts,lo,hi=[np.array([float(r[k]) for r in obs]) for k in ['pp','lower','upper']]
    ax.errorbar(pts,y+.125-j*.25,xerr=[pts-lo,hi-pts],fmt='o',ms=5,capsize=3,color=color,label=label)
ax.axvline(0,color='#8B9BAD',lw=1,zorder=0)
ax.set_xlim(-.15,1.02)
ax.set_xlabel('MCS 7 下联合方法的达标率差值（百分点）',labelpad=8)
for j,(mode,color) in enumerate([(7,'#39628D'),(2,'#92B3CA')]):
    vals=[float(means[mode,g]['ul_failed_pct']) for g in names]
    bars=bx.barh(y+.17-.34*j,vals,.31,color=color,label=f'MCS {mode}')
    for b,v in zip(bars,vals):
        bx.text(v+.35,b.get_y()+b.get_height()/2,f'{v:.1f}%' if v>=.05 else ('0%' if not v else '<0.05%'),va='center',fontsize=10)
bx.set_xlim(0,26)
bx.xaxis.set_major_formatter(PercentFormatter(100,decimals=0))
bx.set_xlabel('上传失败的请求占全部生成请求的比例',labelpad=8)
for a in [ax,bx]:
    a.set_yticks(y,names)
    a.set_ylim(-.55,5.55)
    a.grid(axis='x',alpha=.18)
    a.set_axisbelow(True)
    a.legend(ncol=2,loc='lower center',bbox_to_anchor=(.5,1),frameon=False)
    a.tick_params(length=0,pad=6)
    for sp in a.spines.values():sp.set_visible(False)
fig.text(.035,.05,'线段为按随机种子配对重采样的 95% 区间。上下行各附加 8 ms 固定开销。无线记录来自离线仿真，未模拟蜂窝切换。',color='#405974',fontsize=11)
fig.savefig(out/'routes.png',dpi=160)
