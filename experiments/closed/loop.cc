// Single logical roadside link; one shared EDF radio queue, a nonpreemptive CPU,
// and past-only signal/CPU feedback in the same ns-3 discrete-event clock.
#include "ns3/core-module.h"
#include "ns3/network-module.h"
#include "ns3/mobility-module.h"
#include "ns3/propagation-module.h"
#include "ns3/wifi-module.h"
#include <bitset>
#include <iostream>
#include <iomanip>
#include <set>
#include <deque>
using namespace ns3;
using namespace std;
constexpr double START=100.,WIRE=8.,TIMER=20.;
static double now(){return Simulator::Now().GetNanoSeconds()*1e-6-START;}
static Time dt(double ms){return NanoSeconds(llround(ms*1e6));}
struct Task {
    double at,slo,nominal,work;
    double edge=-1,start=-1,ready=-1,finish=-1;
    string end="pending";
    int cores=0;
    double deadline()const{return at+slo;}
    double scale()const{return nominal==36?1:1.4;}
};
struct Snapshot {int cap=4,free=4;double queued=0,time=-1000;};
struct Burst{
    unsigned task,frames;
    bool uplink;
    double start,signal=-300;
    bitset<64> seen;
    int selected=0;
    bool closed=false;
};
static vector<Task> jobs;
static vector<Burst> air;
static set<pair<double,unsigned>> radio,cpu;
static int capacity=4,busy=0,previous=2;
static double queued=0,rssi=-300,feedback=-1000;
static bool active=false,successful=false;
static Snapshot report;
static string policy;
static NetDeviceContainer dev;
static deque<double> timesDL,errors;
static unsigned tx=0,tx7=0,tx2=0,ulCount=0,dlCount=0,asked7=0,wideDiff=0,urgentCount=0,urgDiff=0,dlDiff=0;
static double coreTime=0;
static bool verbose=false;
static void pump();
static void dispatch();
static void record(unsigned id,string what){
    Task& q=jobs[id];
    NS_ABORT_MSG_IF(q.end!="pending","duplicate terminal state");
    q.end=what;q.finish=now();
}
static void publish(){
    Snapshot snap{capacity,max(0,capacity-busy),queued,now()};
    Simulator::Schedule(dt(WIRE),[snap](){report=snap;});
}
static double quant(deque<double> x,double p) {
    sort(x.begin(),x.end());
    double z=(x.size()-1)*p;
    size_t a=floor(z),b=ceil(z);
    return x[a]+(x[b]-x[a])*(z-a);
}
static double point(){return timesDL.empty()?15.:quant(timesDL,.5);}
static void enqueue(unsigned id){
    radio.emplace(jobs[id].deadline(),id);
    pump();
}
static void done(unsigned id){
    busy-=jobs[id].cores;
    NS_ABORT_MSG_IF(busy<0,"negative busy");
    Simulator::Schedule(dt(WIRE),[id](){jobs[id].ready=now();enqueue(id);});
    dispatch();
}
static void dispatch(){
    while(!cpu.empty() && capacity>busy){
        unsigned id=cpu.begin()->second;
        cpu.erase(cpu.begin());
        auto& t=jobs[id];queued-=t.nominal;
        int free=capacity-busy;
        double remaining=t.deadline()-now();
        double normal=point();
        double high=normal+(errors.empty()?0:max(0.,quant(errors,.9)));
        if(remaining<=0 || ((busy>0||!cpu.empty()) &&
              t.nominal/(free>=2?1.6:1.)+normal*t.scale()>remaining)){
            record(id,"drop");continue;
        }
        t.start=now();
        t.cores=(free>=2 && remaining-t.nominal-high*t.scale()<.1*t.slo)?2:1;
        busy+=t.cores;
        NS_ABORT_MSG_IF(busy>capacity,"allocation");
        double cost=t.work/(t.cores==2?1.6:1.);
        coreTime+=cost*t.cores;
        Simulator::Schedule(dt(cost),done,id);
    }
    publish();
}
static void observeDL(unsigned id,double sample){
    // A completed or timed-out downlink is reported only after the fact.
    double y=(WIRE+sample)/jobs[id].scale();
    errors.push_back(y-point());
    timesDL.push_back(y);
    if(timesDL.size()>10) timesDL.pop_front();
    if(errors.size()>40) errors.pop_front();
}
static void closeBurst(unsigned seq,bool ok){
    if(!active || seq+1!=air.size() || air.back().closed) return;
    air.back().closed=true;
    auto& b=air[seq];
    unsigned id=b.task;
    successful=ok;
    rssi=ok?b.signal:-300;
    feedback=now();
    if(!b.uplink) observeDL(id,now()-jobs[id].ready);
    if(!ok)record(id,b.uplink?"ul_fail":"dl_fail");
    else if(b.uplink){
        Simulator::Schedule(dt(WIRE),[id](){
            auto& q=jobs[id];q.edge=now();
            cpu.emplace(q.deadline(),id);queued+=q.nominal;
            dispatch();
        });
    }else record(id,now()<=jobs[id].deadline()?"ok":"late");
    // Guard between bursts. In-flight MAC retries are still simulated by ns-3.
    Simulator::Schedule(MicroSeconds(150),[](){rssi=successful?air.back().signal:-300;active=false;pump();});
}
static bool receive(Ptr<NetDevice>,Ptr<const Packet> pkt,uint16_t proto,const Address&){
    if(proto!=0x88B5)return true;
    uint32_t tag[2];pkt->CopyData(reinterpret_cast<uint8_t*>(tag),sizeof(tag));
    if(!active || tag[0]+1!=air.size())return true;
    auto& b=air.back();
    if(b.seen.test(tag[1]) || now()-b.start>=TIMER)return true;
    b.seen.set(tag[1]);
    if(b.seen.count()==b.frames)closeBurst(tag[0],true);
    return true;
}
static void signalRx(unsigned k,Ptr<const Packet> p,uint16_t,WifiTxVector,MpduInfo,SignalNoiseDbm sn,uint16_t){
    if(active && p->GetSize()>=1200 && !air.empty() && k==(air.back().uplink?0u:1u))
        air.back().signal=sn.signal;
}
static void monitorTx(Ptr<const Packet> p,uint16_t,WifiTxVector vec,MpduInfo,uint16_t){
    if(p->GetSize()<1200)return;
    ++tx;
    if(vec.GetMode().GetModulationClass()==WIFI_MOD_CLASS_HE){
        auto m=vec.GetMode().GetMcsValue();tx2+=(m==2);tx7+=(m==7);
    }
}
static int pick(bool relaxed){
    if(!successful || now()-feedback>100. || rssi<-200)return 2;
    double limit=(previous==7?-65.:-63.)-(relaxed?2.:0.);
    return rssi>=limit ? 7:2;
}
static void pump(){
    if(active)return;
    while(!radio.empty()){
        unsigned id=radio.begin()->second;
        radio.erase(radio.begin());
        auto& t=jobs[id];
        bool up=t.ready<0;
        double remain=t.deadline()-now();
        if(remain<=0){record(id,up?"ul_expire":"dl_expire");continue;}
        unsigned n=up?36:(t.nominal==36?24:34);
        NS_ABORT_MSG_IF(report.time>now()-WIRE+1e-5,"future CPU report");
        // Budget without hidden service demand. No CPU time remains on the return leg.
        double base=3*t.scale()+(up?2*WIRE+4:0);
        double processing=up?t.nominal/(report.free>=2?1.6:1.):0;
        double backlog=up?(report.queued/report.cap+(report.free==0?10:0)):0;
        double slack=remain-base-processing-backlog;
        if(policy=="deadline")slack=remain-base-(up?t.nominal:0);
        bool urgent=slack<=.1*t.slo;
        int normal=pick(false),wide=pick(true);
        int mode=policy=="ideal"?0:(policy=="wide" || ((policy=="cross"||policy=="deadline") && urgent)?wide:normal);
        if(mode){
            auto sta=DynamicCast<WifiNetDevice>(dev.Get(up?1:0))->GetRemoteStationManager();
            sta->SetAttribute("DataMode",StringValue(mode==7?"HeMcs7":"HeMcs2"));
            previous=mode;
        }
        if(verbose)cerr<<setprecision(13)<<"D,"<<id<<","<<up<<","<<now()<<","<<remain<<","<<report.time<<","<<report.free<<","<<report.cap<<","<<report.queued<<","<<feedback<<","<<successful<<","<<rssi<<","<<slack<<","<<mode<<"\n";
        ulCount+=up;dlCount+=!up;asked7+=(mode==7);
        urgentCount+=urgent;wideDiff+=(wide!=normal);
        urgDiff+=(urgent && normal!=wide);dlDiff+=(!up&&urgent&&normal!=wide);
        active=true;
        unsigned seq=air.size();
        air.push_back({id,n,up,now(),-300,{},mode});
        Simulator::Schedule(dt(TIMER),closeBurst,seq,false);
        uint32_t payload[300]={seq};
        for(unsigned j=0;j<n;++j){
            payload[1]=j;
            dev.Get(up?1:0)->Send(Create<Packet>(reinterpret_cast<uint8_t*>(payload),sizeof(payload)),dev.Get(up?0:1)->GetAddress(),0x88B5);
        }
        return;
    }
}
int main(int argc,char** argv){
    if(argc<3)return 2;
    policy=argv[2];verbose=argc>3;
    if(policy!="radio"&&policy!="wide"&&policy!="cross"&&policy!="ideal"&&policy!="deadline")return 3;
    RngSeedManager::SetSeed(8249);RngSeedManager::SetRun(stoul(argv[1]));
    Config::SetDefault("ns3::WifiMacQueue::MaxDelay",TimeValue(MilliSeconds(20)));
    NodeContainer nodes;nodes.Create(2);
    MobilityHelper mob;mob.SetMobilityModel("ns3::ConstantPositionMobilityModel");mob.Install(nodes);
    auto a=nodes.Get(0)->GetObject<MobilityModel>(),b=nodes.Get(1)->GetObject<MobilityModel>();
    auto channel=CreateObject<YansWifiChannel>();
    auto matrix=CreateObject<MatrixPropagationLossModel>();
    channel->SetPropagationLossModel(matrix);
    channel->SetPropagationDelayModel(CreateObject<ConstantSpeedPropagationDelayModel>());
    YansWifiPhyHelper phy;phy.SetChannel(channel);
    phy.Set("ChannelSettings",StringValue("{58, 80, BAND_5GHZ, 0}"));
    for(auto attr:{"TxPowerStart","TxPowerEnd"})phy.Set(attr,DoubleValue(20));
    phy.Set("TxGain",DoubleValue(0));phy.Set("RxGain",DoubleValue(0));
    WifiHelper wifi;wifi.SetStandard(WIFI_STANDARD_80211ax);
    if(policy=="ideal")wifi.SetRemoteStationManager("ns3::IdealWifiManager");
    else wifi.SetRemoteStationManager("ns3::ConstantRateWifiManager","DataMode",StringValue("HeMcs2"),"ControlMode",StringValue("OfdmRate6Mbps"));
    WifiMacHelper mac;mac.SetType("ns3::AdhocWifiMac");
    dev=wifi.Install(phy,mac,nodes);wifi.AssignStreams(dev,1);
    for(unsigned k=0;k<2;k++){
        dev.Get(k)->SetReceiveCallback(MakeCallback(&receive));
        auto ph=DynamicCast<WifiNetDevice>(dev.Get(k))->GetPhy();
        if(!ph->TraceConnectWithoutContext("MonitorSnifferRx",MakeBoundCallback(&signalRx,k)))return 4;
        if(!ph->TraceConnectWithoutContext("MonitorSnifferTx",MakeCallback(&monitorTx)))return 5;
    }
    unsigned nc,nk,nt;cin>>nc>>nk>>nt;
    for(unsigned i=0;i<nc;i++){
        double gain,dist;cin>>gain>>dist;
        Simulator::Schedule(dt(START+50*i),[=](){b->SetPosition(Vector(dist,0,0));matrix->SetLoss(a,b,-gain,true);});
    }
    for(unsigned i=0;i<nk;i++){
        double ms;int lim;cin>>ms>>lim;
        Simulator::Schedule(dt(START+ms),[lim](){capacity=lim;dispatch();});
    }
    for(unsigned i=0;i<nt;i++){
        Task q;cin>>q.at>>q.slo>>q.nominal>>q.work;
        jobs.push_back(q);
        Simulator::Schedule(dt(START+q.at),enqueue,i);
    }
    if(!cin || !nt)return 6;
    Simulator::Stop(dt(START+50*nc));
    Simulator::Run();
    NS_ABORT_MSG_IF(active||!radio.empty()||!cpu.empty()||busy||queued,"not drained");
    cout<<setprecision(12)<<tx<<" "<<tx2<<" "<<tx7<<" "<<ulCount<<" "<<dlCount<<" "<<asked7<<" "<<urgentCount<<" "<<wideDiff<<" "<<urgDiff<<" "<<dlDiff<<" "<<coreTime<<"\n";
    for(auto& t:jobs){
        NS_ABORT_MSG_IF(t.end=="pending"||t.finish<t.at,"lost task");
        cout<<t.end<<" "<<t.finish-t.at<<" "<<t.cores<<" "<<t.edge<<" "<<t.start<<" "<<t.ready<<"\n";
    }
    Simulator::Destroy();
}
