from pathlib import Path
import sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from .stats import read
from .run import directory
radio,out=map(Path,sys.argv[1:3])
suffix='_primary' if '--primary' in sys.argv else ''
effects={(int(r['baseline']),r['group']):r for r in read(out/('paired'+suffix+'.csv')) if r['speed']=='1.0' and r['arm']=='E'}
means={(int(r['mode']),r['group']):r for r in read(out/('averages'+suffix+'.csv')) if r['speed']=='1.0' and r['arm']=='E'}
plt.rcParams.update({'font.sans-serif':['Noto Sans CJK SC','Noto Sans CJK JP','DejaVu Sans'],
                     'font.size':11,'axes.unicode_minus':False,
                     'text.color':'#172F48','axes.labelcolor':'#172F48',
                     'xtick.color':'#384C62','ytick.color':'#172F48'})
fig,axes=plt.subplots(1,2,figsize=(12.2,6.2))
fig.subplots_adjust(left=.09,right=.945,bottom=.196,top=.723,wspace=.28)
fig.text(.036,.9,'宝安六路线   |   动态选档相对两种固定档位的 SLO 达标率变化',fontsize=18,weight='bold')
fig.text(.036,.818,'原始轨迹速度   ·   边缘统一用联合方法 E   ·   单位为百分点   ·   正值表示动态选档更好',color='#405974',fontsize=12)
names=['R'+str(i) for i in range(1,7)]+['all']
for ax,m in zip(axes,(2,7)):
    ax.axvspan(-.5 if m==2 else -2,0,color='#fbf2ea',alpha=.8)
    ax.axvline(0,color='#8294A2',lw=1)
    ax.axhspan(-.48,.48,color='#e9f4f1',zorder=-1)
    ax.set_title(f'相对固定 MCS {m}',loc='left',fontsize=14,pad=11,weight='bold')
    for y,g in zip(range(6,-1,-1),names):
        d,lo,hi=[float(effects[m,g][k]) for k in ['delta_pp','lower','upper']]
        c='#C15125' if d<0 else ('#007A6E' if g=='all' else '#316391')
        ax.errorbar(d,y,xerr=[[d-lo],[hi-d]],fmt='o',ms=7 if g=='all' else 5,capsize=4,color=c)
        ax.text(hi+(.045 if m==2 else .55),y,f'{d:+.3f}',va='center',fontsize=11,color=c,weight='bold' if not y else 'normal')
    ax.set_xlim((-.125,1.44) if m==2 else (-1.1,18.6))
    ax.set_xticks([0,.3,.6,.9,1.2] if m==2 else [0,4,8,12,16])
    ax.set_yticks(range(6,-1,-1),names[:-1]+['总体'])
    ax.set_ylim(-.5,6.6)
    ax.grid(axis='x',alpha=.16)
    ax.tick_params(length=0,pad=8)
    for sp in ax.spines.values(): sp.set_visible(False)
fig.text(.036,.056,'两幅图横轴尺度不同。每条路线覆盖 3 档负载与 20 个新种子，线段为配对重采样的 95% 区间。总体对各路线和负载等权。',color='#405974',fontsize=11)
fig.savefig(out/'rate_comparison.png',dpi=160)
plt.close(fig)

# Display the channel in the background only for diagnosis; the controller uses lagged received signal.
r,s=5,120
arr={m:np.loadtxt(radio/directory(r,1.,m)/f'{s}.txt')[:-20] for m in (2,7,0)}
n=len(arr[0])
time=np.arange(n)/20
fig,(ax,bx,cx)=plt.subplots(3,1,figsize=(12,6.6),sharex=True,gridspec_kw={'height_ratios':[2,1.1,1.55]})
fig.subplots_adjust(left=.13,right=.96,bottom=.18,top=.78,hspace=.17)
fig.text(.035,.905,'R5 单次回放   |   收到强信号时升档，链路转弱时退回 MCS 2',fontsize=17,weight='bold')
fig.text(.035,.838,'种子 120   ·   上一时隙上下行均成功才允许高速发送   ·   无接收记录时信号曲线留空',fontsize=11.5,color='#425A74')
x=arr[0][:,5].copy()
x[x<-200]=np.nan
ax.plot(time,x,lw=1.2,color='#284E79')
for y,c in [(-63,'#158379'),(-65,'#BA5324')]:ax.axhline(y,color=c,ls='--',lw=1.0)
ax.set_ylabel('收到的上行信号\n（dBm）',rotation=0,labelpad=44,va='center')
ax.set_ylim(-84,np.nanmax(x)+2)
ax.set_yticks([-80,-70,-60,-50])
bx.step(time,arr[0][:,4],color='#078673',where='post',lw=1.5)
bx.set_ylim(0,9)
bx.set_yticks([2,7],['2','7'])
bx.set_ylabel('动态档位',rotation=0,labelpad=48,va='center')
for y,m in enumerate((2,7,0)):
    bad=arr[m][:,1]<0
    cx.fill_between(time,y-.24,y+.24,where=bad,step='post',color='#C75A30')
    cx.scatter(time[bad],np.full(bad.sum(),y),s=4,color='#C75A30')
cx.set_yticks([2,1,0],['动态','固定 7','固定 2'])
cx.set_ylim(-.55,2.55)
cx.set_ylabel('上行超时',rotation=0,labelpad=28,va='center')
cx.set_xlabel('轨迹时间（秒）')
for ax in (ax,bx,cx):
    ax.set_xlim(0,n/20)
    ax.grid(axis='x',alpha=.2)
    ax.tick_params(length=0,pad=6)
    for sp in ax.spines.values():sp.set_visible(False)
fig.text(.035,.038,'上图虚线为 −63 dBm 升档和 −65 dBm 降档阈值。下图橙色时段表示上行探测未在 20 ms 内收齐。末段弱覆盖时，低档也会失败。',fontsize=10.8,color='#425A74')
fig.savefig(out/'r5_example.png',dpi=145)
