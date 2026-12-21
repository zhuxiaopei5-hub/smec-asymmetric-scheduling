"""Paired differences, showing the resource tradeoff across task classes."""
from pathlib import Path
from statistics import mean
import csv,sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
root=Path(sys.argv[1])
with (root/'seeds.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
navy='#152D46'
plt.rcParams.update({'font.sans-serif':['Noto Sans CJK SC','Noto Sans CJK JP','DejaVu Sans'],
    'axes.unicode_minus':False,'font.size':11,'text.color':navy,
    'xtick.color':'#50657A','ytick.color':navy,'axes.labelcolor':navy})
labels=[('all','base','总体  /  原有策略'),('all','margin','总体  /  固定 12%'),
        ('short','margin','短任务  /  固定 12%'),('long','margin','长任务  /  固定 12%'),
        ('all','adaptive','总体  /  上版自适应'),('all','split','总体  /  固定分类')]
def series(case,g,ref):
    return [float(v['pp']) for v in rows if v['group']==g and v['case']==case and v['ref']==ref]
values=[v for case in ('main','switch') for g,ref,_ in labels for v in series(case,g,ref)]
span=max(values+[0])-min(values+[0])
left=min(values+[0])-.085*span
right=max(values+[0])+.085*span
fig,axes=plt.subplots(1,2,figsize=(14,7))
fig.subplots_adjust(left=.155,right=.924,bottom=.186,top=.739,wspace=.62)
fig.text(.036,.892,'区分长短任务后，哪些请求更容易按时返回？',fontsize=20,weight='bold')
fig.text(.036,.818,'横轴为分类自适应减去各行对照组的达标率差值（百分点）。零线右侧表示分类自适应更好。',fontsize=12,color='#415970')
for ax,(case,title) in zip(axes,[('main','固定负载  ·  5 个种子'),('switch','动态切换  ·  8 个种子')]):
    ax.set_title(title,loc='left',pad=12,weight='bold',fontsize=13)
    ax.set_xlim(left,right)
    ax.set_ylim(5.58,-.58)
    ax.set_yticks(range(len(labels)),[label for _,_,label in labels])
    ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.tick_params(length=0,pad=7)
    ax.grid(axis='x',c='#E0E8EF',lw=.8)
    ax.spines[:].set_visible(False)
    ax.axvline(0,color='#748698',lw=1.25)
    ax.axhspan(.5,3.5,color='#EEF4FA',zorder=-1)
    for i,(g,ref,label) in enumerate(labels):
        vals=series(case,g,ref)
        assert len(vals)==(5 if case=='main' else 8)
        avg=mean(vals)
        color='#037A72' if avg>0 else '#B9501E'
        ax.plot([min(vals),max(vals)],[i,i],lw=2.4,c=color,alpha=.28)
        ax.scatter(vals,[i]*len(vals),s=33,c=color,alpha=.48,lw=0,zorder=3)
        ax.scatter(avg,i,marker='D',s=78,color=color,edgecolors='white',lw=.9,zorder=4)
        ax.text(1.02,i,f'{avg:+.3f}',transform=ax.get_yaxis_transform(),ha='left',va='center',fontsize=11.5,color=color,fontweight='bold')
fig.text(.036,.06,'圆点为各随机种子的配对差值，菱形和数字为均值。固定分类给短任务留 6% 余量、长任务留 18%。达标率计入所有生成请求。',color='#425A73',fontsize=10.7)
fig.savefig(root/'class-margin.png',dpi=170)
