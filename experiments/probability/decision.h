// Edge decisions take only current observations. Class-specific samples are
// updated at completion, including responses that miss the deadline.
namespace edge {
using Samples=std::deque<double>;
static Samples work[2],down[2];
static std::string arm;
static void observe(Samples& q,double x){
    q.push_back(x);
    if(q.size()>40) q.pop_front();
}
struct Decision {
    int cores=0;
    double p1=-1,p2=-1;
    bool discard=false,boost=false;
};
static Decision decide(double nominal,double scale,double slo,double left,
                       int free,bool competing,double pointDL,double highDL){
    Decision d;
    bool fast=free>=2;
    d.discard=nominal/(fast?1.6:1.)+pointDL*scale>left;
    d.boost=fast && left-nominal-highDL*scale<.1*slo;
    auto& w=work[nominal!=36];
    auto& net=down[nominal!=36];
    if(w.size()>=10 && net.size()>=10){
        int a=0,b=0;
        for(double x:w) for(double y:net){
            a+=x+y<=left;
            b+=x/1.6+y<=left;
        }
        double n=double(w.size()*net.size());
        d.p1=a/n; d.p2=b/n;
        if(arm=="drop" || arm=="both") d.discard=(fast?b:a)<.30*n;
        if(arm=="boost" || arm=="both") d.boost=fast && (b-a)>=.20*n;
    }
    if(left>0 && !(competing && d.discard))d.cores=d.boost?2:1;
    return d;
}
}
