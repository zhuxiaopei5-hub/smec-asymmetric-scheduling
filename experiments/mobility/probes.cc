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
int main(int argc,char** argv){
    if(argc!=3) return 2;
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
    wifi.SetRemoteStationManager("ns3::ConstantRateWifiManager","DataMode",StringValue(std::string("HeMcs")+argv[2]),
                                 "ControlMode",StringValue("OfdmRate6Mbps"));
    WifiMacHelper mac; mac.SetType("ns3::AdhocWifiMac");
    auto dev=wifi.Install(phy,mac,nodes);
    wifi.AssignStreams(dev,1);
    for(int i=0;i<2;i++) dev.Get(i)->SetReceiveCallback(MakeCallback(&Receive));
    double gain,dist;
    while(std::cin>>gain>>dist) {
        int t=100+25*bursts.size();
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
                 <<bursts[k].seen.count()<<" "<<bursts[k+1].seen.count()<<"\n";
    Simulator::Destroy();
}
