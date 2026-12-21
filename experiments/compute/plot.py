import csv
from pathlib import Path
import sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FormatStrFormatter

root = Path(sys.argv[1])
with (root/'paired.csv').open(encoding='utf-8-sig') as stream:
    rows={r['group']:r for r in csv.DictReader(stream)
          if r['arm']=='Available' and r['baseline']=='History'}
plt.rcParams.update({'font.sans-serif':['Noto Sans CJK SC','Noto Sans CJK JP','DejaVu Sans'],
                     'font.size':12, 'axes.unicode_minus':False,
                     'text.color':'#182D43','axes.labelcolor':'#182D43',
                     'xtick.color':'#44566A','ytick.color':'#182D43'})
fig,ax=plt.subplots(figsize=(10.6,5.4))
fig.subplots_adjust(left=.14, bottom=.22,top=.75,right=.96)
fig.text(.04,.915,'按可用核心数估计计算耗时，收益主要出现在网络好坏切换时',fontsize=17,weight='bold')
fig.text(.04,.846,'相对同类任务最近 10 次计算耗时中位数，按时率平均提高 0.66 个百分点',fontsize=12)
colors=['#386896','#128276','#A7214E']
for j,load in enumerate(['0.55','0.85','1.1']):
    for i,s in enumerate(['stable','spike','congestion','switch']):
        row=rows[s+'/'+load]
        d,l,h=[float(row[k]) for k in ('delta_pp','lower','upper')]
        ax.errorbar(d,3-i+(.19-j*.19),xerr=[[d-l],[h-d]],color=colors[j],fmt='o',capsize=3,
                    label='负载 '+format(float(load),'.2f') if not i else None)
ax.set_yticks([3,2,1,0],['稳定','短暂尖峰','持续拥塞','好坏切换'])
ax.set_ylim(-.52,3.5)
ax.set_xlim(-.07,2.8)
ax.xaxis.set_major_formatter(FormatStrFormatter('%.1f'))
ax.legend(ncol=3,loc='upper right',frameon=False)
ax.set_xlabel('按时完成率差值（百分点）',labelpad=7)
ax.axvline(0,color='#8294a3',lw=1,zorder=0)
ax.grid(axis='x',alpha=.2)
for sp in ax.spines.values():sp.set_visible(False)
ax.tick_params(length=0,pad=7)
fig.text(.04,.026,'四核 CPU 课程模型   ·   每点 10 个配对种子   ·   线段为 95% 配对重采样区间   ·   正值表示按可用核数判断更好',fontsize=10,color='#485C71')
fig.savefig(root/'paired_effect.png',dpi=180)
