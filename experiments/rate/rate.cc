#include <iomanip>
// A logical roadside transmitter and a vehicle. Reciprocal RT path gains from stdin.
// Emit a completion time only if every distinct frame arrives before the 20 ms timer.
#include "ns3/core-module.h"
#include "ns3/mobility-module.h"
#include "ns3/network-module.h"
#include "ns3/wifi-module.h"
#include "ns3/propagation-module.h"
#include <iostream>
#include <vector>
#include <bitset>
using namespace ns3;
struct Burst {
    double start, completion=-1;
    unsigned count;
    std::bitset<64> seen;
};
static std::vector<Burst> bursts;
static bool Receive(Ptr<NetDevice>,Ptr<const Packet> pkt,uint16_t proto,const Address&) {
    if(proto!=0x88B5) return true;
    uint32_t tag[2];
    pkt->CopyData(reinterpret_cast<uint8_t*>(tag),sizeof(tag));
    auto& b=bursts.at(tag[0]);
    double ms=Simulator::Now().GetNanoSeconds()*1e-6-b.start;
    if(ms<=20.0 && ms>0) {
        b.seen.set(tag[1]);
        if(b.seen.count()==b.count && b.completion<0) b.completion=ms;
    }
    return true;
}
static void Send(Ptr<NetDevice> src,Ptr<NetDevice> dst,unsigned id) {
    uint32_t payload[300]={id};
    for(unsigned k=0;k<bursts[id].count;++k) {
        payload[1]=k;
        src->Send(Create<Packet>(reinterpret_cast<uint8_t*>(payload),sizeof(payload)),dst->GetAddress(),0x88B5);
    }
}
// Each decision is taken 2 ms before the next slot, before the gain update.
// Only the receiver's last decoded uplink HE frame and closed burst timers are used.
struct Slot {
    double lastRssi=-300.;
    unsigned selected=2, tx2=0, tx7=0;
};
static std::vector<Slot> slots;
static void Signal(Ptr<const Packet> p,uint16_t,WifiTxVector tx,MpduInfo,SignalNoiseDbm sn,uint16_t) {
    if (p->GetSize()<1200 || tx.GetMode().GetModulationClass()!=WIFI_MOD_CLASS_HE) return;
    auto t=Simulator::Now().GetNanoSeconds()-100000000;
    if(t<0 || t%50000000<25000000 || t%50000000>45000000) return;
    if (size_t(t/50000000)<slots.size()) slots[t/50000000].lastRssi=sn.signal;
}
static void Tx(Ptr<const Packet> p,uint16_t,WifiTxVector tx,MpduInfo,uint16_t) {
    if (p->GetSize()<1200 || tx.GetMode().GetModulationClass()!=WIFI_MOD_CLASS_HE) return;
    auto t=Simulator::Now().GetNanoSeconds()-100000000;
    if (t<0 || size_t(t/50000000)>=slots.size()) return;
    Slot& slot=slots[t/50000000];
    auto mcs=tx.GetMode().GetMcsValue();
    if(mcs==2) slot.tx2++;
    else if(mcs==7) slot.tx7++;
    else NS_FATAL_ERROR("unexpected HE transmission");
}
static unsigned Choose(unsigned i) {
    if (!i) return 2;
    const Slot& prev=slots[i-1];
    if (bursts[2*i-2].completion<0 || bursts[2*i-1].completion<0) return 2;
    if(prev.selected==7) return prev.lastRssi>=-65.0 ? 7 : 2;
    return prev.lastRssi>=-63.0 ? 7 : 2;
}
int main(int argc,char** argv){
    if(argc!=3) return 2;
    unsigned fixed=std::stoul(argv[2]);
    if(fixed!=0 && fixed!=2 && fixed!=7) return 3;
    RngSeedManager::SetSeed(8249);
    RngSeedManager::SetRun(std::stoul(argv[1]));
    NodeContainer nodes; nodes.Create(2);
    MobilityHelper mob; mob.SetMobilityModel("ns3::ConstantPositionMobilityModel"); mob.Install(nodes);
    auto a=nodes.Get(0)->GetObject<MobilityModel>();
    auto b=nodes.Get(1)->GetObject<MobilityModel>();
    auto channel=CreateObject<YansWifiChannel>();
    auto matrix=CreateObject<MatrixPropagationLossModel>();
    channel->SetPropagationLossModel(matrix);
    channel->SetPropagationDelayModel(CreateObject<ConstantSpeedPropagationDelayModel>());
    YansWifiPhyHelper phy;
    phy.SetChannel(channel);
    phy.Set("ChannelSettings",StringValue("{58, 80, BAND_5GHZ, 0}"));
    phy.Set("TxPowerStart",DoubleValue(20));
    phy.Set("TxPowerEnd",DoubleValue(20));
    phy.Set("TxGain",DoubleValue(0)); phy.Set("RxGain",DoubleValue(0));
    WifiHelper wifi; wifi.SetStandard(WIFI_STANDARD_80211ax);
    wifi.SetRemoteStationManager("ns3::ConstantRateWifiManager","DataMode",StringValue(fixed==7?"HeMcs7":"HeMcs2"),
                                 "ControlMode",StringValue("OfdmRate6Mbps"));
    WifiMacHelper mac; mac.SetType("ns3::AdhocWifiMac");
    auto dev=wifi.Install(phy,mac,nodes);
    wifi.AssignStreams(dev,1);
    for(int i=0;i<2;i++) dev.Get(i)->SetReceiveCallback(MakeCallback(&Receive));
    auto rx=DynamicCast<WifiNetDevice>(dev.Get(0))->GetPhy();
    if(!rx->TraceConnectWithoutContext("MonitorSnifferRx",MakeCallback(&Signal)))return 4;
    for(unsigned k=0;k<2;k++)
        if(!DynamicCast<WifiNetDevice>(dev.Get(k))->GetPhy()->TraceConnectWithoutContext("MonitorSnifferTx",MakeCallback(&Tx)))return 5;
    double gain,dist;
    while(std::cin>>gain>>dist) {
        int t=100+25*bursts.size();
        unsigned i=slots.size();
        slots.emplace_back();
        Simulator::Schedule(MilliSeconds(t-2),[dev,i,fixed](){
            unsigned m=fixed ? fixed : Choose(i);
            slots[i].selected=m;
            if(!fixed && i && slots[i-1].selected!=m)
                for(unsigned k=0;k<2;k++)
                    DynamicCast<WifiNetDevice>(dev.Get(k))->GetRemoteStationManager()->SetAttribute(
                        "DataMode",StringValue(m==7?"HeMcs7":"HeMcs2"));
        });
        Simulator::Schedule(MilliSeconds(t-1),[=](){
            b->SetPosition(Vector(dist,0,0));
            matrix->SetLoss(a,b,-gain,true);
        });
        for(unsigned j=0;j<2;++j) {
            unsigned id=bursts.size();
            bursts.push_back({double(t+25*j),-1,j?36u:24u,{}});
            Simulator::Schedule(MilliSeconds(t+25*j),Send,dev.Get(j),dev.Get(1-j),id);
        }
    }
    Simulator::Stop(MilliSeconds(200+25*bursts.size()));
    Simulator::Run();
    for(unsigned k=0;k<bursts.size();k+=2)
        std::cout<<bursts[k].completion<<" "<<bursts[k+1].completion<<" "
                 <<bursts[k].seen.count()<<" "<<bursts[k+1].seen.count()<<" "
                 <<slots[k/2].selected<<" "<<std::setprecision(15)<<slots[k/2].lastRssi<<std::setprecision(6)
                 <<" "<<slots[k/2].tx2<<" "<<slots[k/2].tx7<<"\n";
    Simulator::Destroy();
}
