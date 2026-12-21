import csv,sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
root=Path(sys.argv[1])
with (root/'paired.csv').open(encoding='utf-8-sig') as f:
    idx={(r['comparison'],r['group']):float(r['delta_pp']) for r in csv.DictReader(f)
         if r['cv']=='0.3' and r['capacity']=='dynamic'}
plt.rcParams.update({'font.sans-serif':['Noto Sans CJK SC','Noto Sans CJK JP','DejaVu Sans'],
                     'font.size':12, 'axes.unicode_minus':False,
                     'text.color':'#172F48','axes.labelcolor':'#172F48',
                     'xtick.color':'#384C62','ytick.color':'#172F48'})
fig,axes=plt.subplots(1,2,figsize=(12.3,5.6))
fig.subplots_adjust(left=.13,right=.975,bottom=.23,top=.706,wspace=.34)
fig.text(.036,.897,'联合方法在不同网络和负载下的 SLO 达标率变化',fontsize=19,weight='bold')
fig.text(.036,.816,'动态 2～4 核，计算量 CV 30%   /   图中数值为百分点，绿色代表提升，橙色代表下降。',color='#405974',fontsize=12)
scenarios=['stable','spike','congestion','switch']
tensors=[[[idx[cmp,s+'/'+l] for l in ['0.55','0.85','1.1']] for s in scenarios] for cmp in ['E-A','E-B']]
mx=max(abs(d) for mat in tensors for row in mat for d in row)
for ax,mat,title in zip(axes,tensors,['相对 SMEC 历史基线（E − A）','相对仅用可用核数（E − B）']):
    ax.imshow(mat,cmap=LinearSegmentedColormap.from_list('d',['#CA592A','#F8F7F1','#006C64']),
              norm=TwoSlopeNorm(vmin=-mx,vcenter=0,vmax=mx),aspect='auto')
    ax.set_title(title,pad=13,fontsize=14,weight='bold')
    ax.set_xticks(range(3),['低负载 0.55','中负载 0.85','高负载 1.10'],fontsize=11)
    ax.set_yticks(range(4),['稳定','短暂尖峰','持续拥塞','好坏切换'])
    for i,row in enumerate(mat):
        for j,d in enumerate(row):
            ax.text(j,i,f'{d:+.3f}',ha='center',va='center',color='white' if d>=.55*mx or d<-.8*mx else '#102C42',weight='bold',fontsize=13)
    for sp in ax.spines.values(): sp.set_visible(False)
    ax.tick_params(length=0,pad=8)
fig.text(.036,.052,'各格取 20 个独立测试种子的配对均值。两图共用色阶。所有生成请求均计入分母，丢弃和执行后超时均计为失败。',fontsize=11,color='#405974')
fig.savefig(root/'joint.png',dpi=155)
