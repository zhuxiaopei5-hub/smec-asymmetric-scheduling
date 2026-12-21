"""Directly plotted paired results, no smoothing or synthetic error bars."""
import csv,sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
root=Path(sys.argv[1])
def read(name):
    with (root/name).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
means={(r['policy'],r['group']):float(r['ok']) for r in read('means.csv')}
rows=read('seeds.csv')
colors={'cross':'#04796F','radio':'#527394','deadline':'#475A77','ideal':'#98612D','wide':'#476999'}
labels={'cross':'跨层选档','radio':'信号规则','deadline':'截止时间','wide':'始终放宽','ideal':'IdealWifiManager'}
plt.rcParams.update({'font.sans-serif':['Noto Sans CJK SC','Noto Sans CJK JP','DejaVu Sans'],'font.size':11,
 'axes.unicode_minus':False,'text.color':'#172F48','axes.labelcolor':'#172F48',
 'xtick.color':'#384C62','ytick.color':'#172F48'})
fig,(left,right)=plt.subplots(1,2,figsize=(12,5.8),gridspec_kw={'width_ratios':[.87,1.13]})
fig.subplots_adjust(left=.176,right=.973,bottom=.236,top=.718,wspace=.65)
fig.text(.035,.895,'宝安六路线闭环实验   |   边缘反馈能提高无线选档的达标率吗？',fontsize=18,weight='bold')
fig.text(.035,.815,'无线收发与边缘计算共享仿真时钟，失败与丢弃均计入分母。两图按路线和负载等权。',fontsize=11.5,color='#405974')
order=sorted(labels,key=lambda k:means[k,'all'])
xmin=min(means[p,'all'] for p in order)-.12
xmax=max(means[p,'all'] for p in order)+.34
left.set_xlim(xmin,xmax)
for j,p in enumerate(order):
    x=means[p,'all']
    left.scatter(x,j,color=colors[p],s=76,zorder=4)
    left.text(x+.055,j,f'{x:.3f}%',va='center',color=colors[p],weight='bold')
left.set_yticks(range(len(order)),[labels[p] for p in order])
left.set_ylim(-.5,len(order)-.5)
left.set_xlabel('按时返回率（%）',labelpad=10)
left.set_title('各策略总体达标率',fontsize=13,pad=16,weight='bold')
bases=['ideal','wide','deadline','radio']
right.axvline(0,color='#7F91A3',lw=1.1)
for j,b in enumerate(bases):
    vals=[float(r['pp']) for r in rows if r['policy']=='cross' and r['baseline']==b and r['group']=='all']
    x=sum(vals)/len(vals)
    c='#08786B' if x>=0 else '#B45423'
    right.plot([min(vals),max(vals)],[j,j],color=c,alpha=.5,lw=1.3)
    right.scatter(vals,[j]*len(vals),s=26,color=c,alpha=.55)
    right.scatter([x],[j],marker='D',s=57,color=c,edgecolor='white',zorder=4)
    right.text(x,j+.195,f'{x:+.3f}',ha='center',color=c,weight='bold')
right.set_yticks(range(4),[labels[b] for b in bases])
right.set_ylim(-.4,3.6)
right.set_xlabel('跨层策略减去对应策略（百分点）',labelpad=10)
right.margins(x=.125)
right.set_title('跨层策略相对各组的差值',fontsize=13,pad=16,weight='bold')
for ax in [left,right]:
    ax.grid(axis='x',alpha=.2)
    ax.set_axisbelow(True)
    ax.tick_params(length=0,pad=6)
    for sp in ax.spines.values():sp.set_visible(False)
fig.text(.035,.05,'右图圆点为 5 个种子各自的平均差值，菱形为总体均值。线段连接样本最小值与最大值，不表示置信区间。',color='#43596E',fontsize=10.5)
fig.savefig(root/'closed.png',dpi=160)
