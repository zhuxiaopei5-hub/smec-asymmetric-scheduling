"""Draw paired seed-level effects with common units and scales."""
from pathlib import Path
import sys,csv
from statistics import mean
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
root=Path(sys.argv[1])
with (root/'seeds.csv').open(encoding='utf-8-sig') as f:
    rows=list(csv.DictReader(f))
navy='#152E49'
plt.rcParams.update({'font.sans-serif':['Noto Sans CJK SC','Noto Sans CJK JP','DejaVu Sans'],
    'axes.unicode_minus':False,'font.size':11,'text.color':navy,
    'xtick.color':'#4B6073','ytick.color':navy,'axes.labelcolor':navy})
labels=[('base','原有策略'),('margin','固定 12%'),('fixed24','固定 24%'),
        ('queue','只看积压'),('variation','只看波动')]
def series(case,ref):
    return [float(v['pp']) for v in rows if v['group']=='all' and v['case']==case and v['ref']==ref]
values=[v for case in ('main','switch') for ref,_ in labels for v in series(case,ref)]
span=max(values+[0])-min(values+[0])
left=min(values+[0])-.09*span
right=max(values+[0])+.09*span
fig,axes=plt.subplots(1,2,figsize=(13,6.3))
fig.subplots_adjust(left=.114,right=.924,bottom=.208,top=.73,wspace=.425)
fig.text(.036,.895,'自适应计算余量能提高多少按时返回率？',fontsize=20,weight='bold')
fig.text(.036,.817,'横轴为自适应策略减去对应对照组的达标率差值（百分点）。零线右侧表示自适应更好。',fontsize=12,color='#425A73')
for ax,(case,title) in zip(axes,[('main','固定负载  ·  三档负载等权'),('switch','动态负载  ·  每 4 秒切换阶段')]):
    ax.set_title(title,loc='left',pad=15,weight='bold',fontsize=13)
    ax.set_xlim(left,right)
    ax.set_ylim(4.53,-.53)
    ax.set_yticks(range(len(labels)),[label for _,label in labels])
    ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.tick_params(length=0,pad=8)
    ax.grid(axis='x',c='#DEE6EF',lw=.8)
    ax.spines[:].set_visible(False)
    ax.axvline(0,color='#738698',lw=1.2)
    ax.axhspan(-.49,1.49,color='#EFF5FA',zorder=-1)
    for i,(ref,label) in enumerate(labels):
        vals=series(case,ref)
        assert len(vals)==5
        avg=mean(vals)
        color='#08786D' if avg>0 else '#B35320'
        ax.plot([min(vals),max(vals)],[i,i],lw=2.4,c=color,alpha=.26)
        ax.scatter(vals,[i]*len(vals),s=29,c=color,alpha=.46,lw=0,zorder=3)
        ax.scatter(avg,i,marker='D',s=74,color=color,edgecolors='white',lw=.9,zorder=4)
        ax.text(1.02,i,f'{avg:+.3f}',transform=ax.get_yaxis_transform(),ha='left',va='center',fontsize=11.5,color=color,fontweight='bold')
fig.text(.036,.065,'浅色圆点为 5 个种子的配对差值，菱形与右侧数字为均值。两组实验使用不同种子，六条路线等权，全部生成请求计入分母。',color='#425A73',fontsize=10.5)
fig.savefig(root/'adaptive.png',dpi=170)
