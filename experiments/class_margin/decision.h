#pragma once
#include <cmath>
#include <deque>
#include <string>
#include <algorithm>

namespace edge {
using Samples = std::deque<double>;
static Samples work[2],down[2];
static std::string arm;
static void observe(Samples& samples,double x) {
    samples.push_back(x);
    if(samples.size()>40) samples.pop_front();
}
struct Decision {
    int cores=0;
    double alpha=0,cv=-1;
};
static double margin(const std::string& rule,double backlog,double cv,bool short_task) {
    if(cv<0 || rule=="base") return 0;
    if(rule=="margin") return .12;
    if(rule=="split") return short_task?.06:.18;
    const double pressure=std::clamp(backlog/50.,0.,1.);
    const double uncertainty=std::min(.30,.80*cv);
    // Split the old adaptive component equally around the fixed 12% reference.
    if(rule=="class"){
        double half=.5*pressure*uncertainty;
        return short_task?std::min(.12,half):.12+half;
    }
    return pressure*uncertainty;
}
static Decision decide(double nominal,double scale,double slo,double left,int free,
                       bool competing,double pointDL,double highDL,double backlog){
    Decision d;
    const auto& w=work[nominal!=36];
    if(w.size()>=10 && down[nominal!=36].size()>=10){
        double mean=0,ss=0;
        for(double x:w)mean+=x;
        mean/=w.size();
        for(double x:w)ss+=(x-mean)*(x-mean);
        d.cv=std::sqrt(ss/w.size())/mean;
    }
    d.alpha=margin(arm,backlog,d.cv,nominal==36);
    const bool fast=free>=2;
    const double cost=(1+d.alpha)*nominal/(fast?1.6:1.)+pointDL*scale;
    if(left>0 && !(competing && cost>left))
        d.cores=(fast && left-nominal-highDL*scale<.1*slo)?2:1;
    return d;
}
}
