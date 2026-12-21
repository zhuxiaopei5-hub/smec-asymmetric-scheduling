"""Render the course-study plots with matplotlib and installed CJK fonts."""
from pathlib import Path
from statistics import mean
import csv
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

root = Path(sys.argv[1] if len(sys.argv)>1 else 'results/v0.2')
def read(name):
    with (root/name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

plt.rcParams.update({'font.sans-serif':['Noto Sans CJK SC','Noto Sans CJK JP','DejaVu Sans'],
                     'axes.spines.top':False,'axes.spines.right':False,
                     'axes.spines.left':False,'axes.spines.bottom':False,
                     'axes.unicode_minus':False,'font.size':11,'axes.titlepad':12,
                     'text.color':'#142741','axes.labelcolor':'#142741'})
colors = ['#838c9e','#ca8541','#006e68','#5470b5','#a51750']
policies = ['EDF','Point-Point','High-Point','High-Low','High-Adaptive']
loads = [.55,.85,1.10]
scenes = dict(stable='稳定',spike='短暂尖峰',congestion='持续拥塞',switch='好坏切换')
def save(fig,name):
    fig.savefig(root/(name+'.png'),dpi=180,bbox_inches='tight',pad_inches=.2)
    plt.close(fig)

results = read('main/summary.csv')
fig,axes=plt.subplots(2,2,figsize=(11,7.2),sharex=True,sharey=True)
for ax,(scene,label) in zip(axes.flat,scenes.items()):
    for p,c in zip(policies,colors):
        series=[float(r['on_time_mean'])*100 for r in results if r['scenario']==scene and r['policy']==p]
        ax.plot(loads,series,marker='o',lw=2,color=c,label=p)
    ax.set_title(label,loc='left')
    ax.grid(axis='y',alpha=.23)
    ax.set_xticks(loads,['0.55','0.85','1.10'])
    ax.set_ylim(0,103)
    ax.yaxis.set_major_formatter(PercentFormatter(100))
fig.suptitle('四种网络场景下的按时完成率',fontsize=17,y=1.05)
fig.legend(*axes[0,0].get_legend_handles_labels(),loc='upper center',ncol=5,frameon=False,bbox_to_anchor=(.5,1.01))
fig.supxlabel('普通档需求负载   ·   每点为 10 个种子的均值')
fig.subplots_adjust(hspace=.28)
save(fig,'rates')

agg=read('aggregate.csv')
fig,axes=plt.subplots(1,2,figsize=(11,4.6))
for ax in axes:
    for i,r in enumerate(x for x in agg if x['study']=='main'):
        x,y=float(r['wasted_core_fraction']),float(r['on_time_rate'])
        ax.scatter(x,y,s=80,color=colors[i])
        if ax==axes[0] and i>0:continue
        if ax==axes[1] and i==0:continue
        ax.annotate(r['policy'],(x,y),xytext=(6,5),textcoords='offset points',color=colors[i])
    ax.grid(alpha=.2)
    ax.set_xlabel('失败请求占用的核心时间比例（%）')
axes[0].set(xlim=(10,51),ylim=(54,82),ylabel='按时完成率（%）',title='全部五种策略')
axes[1].set(xlim=(13,19.3),ylim=(76.1,79.2),title='局部放大')
fig.tight_layout()
save(fig,'cost')

trace=[r for r in read('main/task_trace.csv') if r['policy']=='High-Adaptive']
trace.sort(key=lambda r:float(r['decision_ms']))
start=next(float(r['decision_ms']) for r in trace if r['outcome']=='dropped' and float(r['alpha'])>0)
trace=[r for r in trace if start-260<=float(r['decision_ms'])<=start+750]
fig,axes=plt.subplots(3,1,figsize=(11,6.6),sharex=True)
x=[float(r['decision_ms']) for r in trace]
for key,label,c in [('point_ms','点估计',colors[2]),('low_ms','较低估计',colors[3]),('n_drop_ms','丢弃依据',colors[4])]:
    axes[0].plot(x,[float(r[key])/(1.4 if r['task_class']=='long' else 1) for r in trace],label=label,c=c)
axes[0].legend(loc='upper left',bbox_to_anchor=(1,1),frameon=False)
axes[0].set_ylabel('归一化下行估计（ms）')
axes[1].plot(x,[float(r['backlog_ms']) for r in trace],color=colors[2])
axes[1].axhspan(5,30,color=colors[2],alpha=.1)
axes[1].set_ylabel('积压 B（ms）')
for drop,c,label in [(False,colors[2],'执行'),(True,colors[4],'丢弃')]:
    points=[(t,float(r['alpha'])) for t,r in zip(x,trace) if (r['outcome']=='dropped')==drop]
    axes[2].scatter(*zip(*points),color=c,s=27,label=label)
axes[2].set_ylabel('权重 α')
axes[2].legend(loc='upper left',bbox_to_anchor=(1,1),frameon=False)
axes[2].set_xlabel('派发时刻（ms）')
for ax in axes:ax.grid(axis='y',alpha=.23)
axes[0].set_title('好坏切换  ·  负载 0.85  ·  种子 20  ·  首次非零权重丢弃附近',loc='left')
fig.tight_layout()
save(fig,'timeline')

fig,axes=plt.subplots(1,2,figsize=(11,4.6))
for ax,field,values,label in [(axes[0],'delay',[0,20,50],'反馈滞后（ms）'),(axes[1],'speed',[1.2,1.6,1.9],'两核加速倍数')]:
    ys=[]
    for val in values:
        pick={r['policy']:float(r['on_time_rate']) for r in agg if r['study']!='availability'
              and float(r['delay'])==(val if field=='delay' else 20) and float(r['speed'])==(val if field=='speed' else 1.6) and r['low']=='5'}
        ys.append(pick['High-Adaptive']-pick['High-Point'])
    ax.bar(list(map(str,values)),ys,color=colors[4],width=.52)
    for j,y in enumerate(ys):ax.text(j,y-.012,f'{y:+.3f}',ha='center',va='top')
    ax.set_ylim(-.5,0)
    ax.set_xlabel(label)
    ax.grid(axis='y',alpha=.19)
axes[0].set_ylabel('按时率差值（百分点）')
fig.suptitle('High-Adaptive 相对 High-Point 的平均差值',fontsize=15)
fig.tight_layout()
save(fig,'sensitivity')

contrasts=read('contrasts.csv')
fig,axes=plt.subplots(1,2,figsize=(11,4.4))
for ax,key,title,c in zip(axes,['adaptive-point','High-Point available-original'],
        ['主实验   积压插值相对固定点估计','补充实验   按可用核心判断相对总按两核判断'],[colors[4],colors[2]]):
    entries=[r for r in contrasts if r['contrast']==key and r['cell'].startswith('load=')]
    for i,r in enumerate(entries):
        d,lo,hi=[float(r[k]) for k in ('delta_pp','lo','hi')]
        ax.errorbar(d,i,xerr=[[d-lo],[hi-d]],color=c,fmt='o',capsize=4)
        ax.annotate(f'{d:+.2f}',(d,i),xytext=(0,11),textcoords='offset points',ha='center',fontsize=12)
    ax.set_yticks([0,1,2],['负载 0.55','负载 0.85','负载 1.10'])
    ax.set_ylim(2.55,-.62)
    ax.margins(x=.14)
    ax.axvline(0,color='#98a0ae',ls='--')
    ax.set_xlabel('按时率差值（百分点）')
    ax.set_title(title,fontsize=12)
fig.tight_layout()
save(fig,'comparison')
