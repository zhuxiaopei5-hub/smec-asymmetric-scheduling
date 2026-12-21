"""Load effects on SLO attainment. Light dots indicate seed-level contrasts."""
from pathlib import Path
from statistics import mean
import csv, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
root=Path(sys.argv[1])
navy='#162E48'
plt.rcParams.update({'font.sans-serif':['Noto Sans CJK SC','Noto Sans CJK JP','DejaVu Sans'],'font.size':11,
    'axes.unicode_minus':False,'text.color':navy,'axes.labelcolor':navy,
    'xtick.color':'#4A5C6F','ytick.color':navy})
fig,axes=plt.subplots(1,2,figsize=(13,6.6))
fig.subplots_adjust(left=.096,right=.978,bottom=.211,top=.713,wspace=.23)
fig.text(.036,.9,'边缘服务器按成功概率调度，能多完成多少请求？',fontsize=20,weight='bold')
fig.text(.036,.825,'纵轴为相对同批可用核数基线的达标率变化（百分点）。每个浅色点代表一个种子，折线连接种子均值。',color='#4C627A',fontsize=12)
panels=[(root,'主实验   /   5 个种子',[('drop','仅改丢弃（30%）','#E58428'),('boost','仅改加速','#087C79'),('both','同时调整','#644C91')]),
        (root/'strict','补充实验   /   3 个新种子',[('strict','丢弃门槛 70%','#1464A0'),('margin','计算余量 12%','#C57226')])]
for ax,(path,title,arms) in zip(axes,panels):
    with (path/'seeds.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    ax.set_title(title,loc='left',fontsize=13,fontweight='bold',pad=12)
    ax.axhline(0,ls='--',color='#5C6D7B',lw=1.3)
    ax.grid(axis='y',c='#E6EAF1',lw=.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0,pad=8)
    ax.spines[:].set_visible(False)
    for i,(arm,label,color) in enumerate(arms):
        x=[];y=[]
        for j,g in enumerate(['L0.55','L0.85','L1.1','all']):
            vals=[float(v['pp']) for v in rows if v['group']==g and v['arm']==arm and v['ref']=='base' and v['case']=='main']
            pos=j+.085*(i-.5*(len(arms)-1))
            ax.scatter([pos]*len(vals),vals,s=29,alpha=.36,color=color,lw=0,zorder=2)
            x.append(pos);y.append(mean(vals))
        ax.plot(x[:3],y[:3],marker='o',ms=6,lw=1.85,color=color,label=label)
        ax.scatter(x[3],y[3],marker='D',color=color,s=48,zorder=3)
    ax.set_xticks(range(4),['0.55','0.85','1.10','总体'])
    ax.set_xlim(-.32,3.30)
    ax.axvspan(2.5,3.4,color='#F2F5FA',zorder=-1)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
    ax.margins(y=.14)
    ax.legend(loc='upper center',bbox_to_anchor=(.5,-.115),frameon=False,ncol=len(arms),fontsize=10.5,columnspacing=1)
fig.text(.036,.038,'横轴为四核名义负载。六条路线等权，全部生成请求计入分母。两图的纵轴刻度不同，右图沿用原加速规则。',fontsize=10.5,color='#4C627A')
fig.savefig(root/'probability.png',dpi=165)
