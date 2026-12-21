import csv,sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
root=Path(sys.argv[1])
with (root/'paired.csv').open(encoding='utf-8-sig') as f:
    idx={(float(r['cv']),r['capacity'],r['group']):r for r in csv.DictReader(f)
         if r['arm']=='Available' and r['baseline']=='History'}
plt.rcParams.update({'font.sans-serif':['Noto Sans CJK SC','Noto Sans CJK JP','DejaVu Sans'],
                     'font.size':12, 'axes.unicode_minus':False,
                     'text.color':'#172F48','axes.labelcolor':'#172F48',
                     'xtick.color':'#384C62','ytick.color':'#172F48'})
fig,(ax,bx)=plt.subplots(1,2,figsize=(12.8,5.45),gridspec_kw={'width_ratios':[1.2,1]})
fig.subplots_adjust(left=.108,right=.975,bottom=.226,top=.73,wspace=.44)
fig.text(.036,.902,'按可用核数估计相对 SMEC 历史中位数的 SLO 达标率变化',fontsize=19,weight='bold')
fig.text(.036,.821,'单位为百分点。正值代表按可用核数估计更好，负值代表历史中位数更好。',color='#405974',fontsize=12)
for j,cap in enumerate(['fixed4','fixed3','dynamic']):
    for i,cv in enumerate([0,.3,.6]):
        r=idx[cv,cap,'all']
        d,l,h=[float(r[k]) for k in ['delta_pp','lower','upper']]
        ax.errorbar(d,2-i+(.20-j*.20),xerr=[[d-l],[h-d]],color=['#41679E','#B84E26','#007869'][j],
                    fmt='o',ms=6,capsize=3,label=['固定 4 核','固定 3 核','动态 2～4 核'][j] if not i else None)
ax.set_xlim(-.53,1.34)
ax.set_ylim(-.49,2.5)
ax.set_yticks([2,1,0],['无波动','CV 30%','CV 60%'])
ax.axvline(0,color='#97a3b0',lw=1.2,zorder=0)
ax.grid(axis='x',alpha=.2)
ax.legend(loc='lower center',bbox_to_anchor=(.5,.99),ncol=3,frameon=False,fontsize=11,columnspacing=1,handletextpad=.3)
ax.set_xticks([-.5,0,.5,1])
scenarios=['stable','spike','congestion','switch']
mat=[[float(idx[.3,'dynamic',s+'/'+l]['delta_pp']) for l in ['0.55','0.85','1.1']] for s in scenarios]
bx.imshow(mat,cmap=LinearSegmentedColormap.from_list('d',['#E6946C','#F8F7F1','#006C64']),
          norm=TwoSlopeNorm(vmin=-.68,vcenter=0,vmax=1.74),aspect='auto')
bx.set_title('动态核数，计算量 CV 30%',pad=11,fontsize=13)
bx.set_xticks([0,1,2],['低负载 0.55','中负载 0.85','高负载 1.10'],fontsize=11)
bx.set_yticks(range(4),['稳定','短暂尖峰','持续拥塞','好坏切换'])
for i,row in enumerate(mat):
    for j,d in enumerate(row):
        bx.text(j,i,f'{d:+.3f}',ha='center',va='center',color='white' if d>=.86 else '#102C42',weight='bold',fontsize=13)
for a in (ax,bx):
    for sp in a.spines.values(): sp.set_visible(False)
    a.tick_params(length=0,pad=8)
fig.text(.036,.052,'左图线段为 20 个种子的配对 95% 重采样区间。CV 为同类任务计算量的标准差与均值之比。右图为各条件的平均差值。',fontsize=11,color='#405974')
fig.savefig(root/'robustness.png',dpi=165)
