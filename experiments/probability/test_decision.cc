// Unit tests for the dispatch rule. No ns-3 or hidden service times needed.
#include <cassert>
#include <deque>
#include <string>
#include <limits>
#include "decision.h"
int main() {
    using namespace edge;
    arm="both";
    auto choose=[](double left,int free=2, bool pressure=true){
        return decide(36,1,100,left,free,pressure,10,12);
    };
    assert(choose(30).p1==-1 && choose(30).cores==0);
    assert(choose(0,2,false).cores==0);
    for(int i=0;i<10;++i){
        observe(work[0],i<3?20:i<5?32:60);
        observe(down[0],10);
    }
    auto t=choose(30);
    assert(t.p1==.3 && t.p2==.5 && t.cores==2); // exactly 20 pp
    assert(choose(30,1).cores==1); // exactly 30%, do not drop
    assert(choose(29,1).cores==0 && choose(29,1,false).cores==1);
    assert(choose(29,2).cores==2); // existing second core changes feasibility
    assert(choose(90).cores==1);
    assert(decide(64,1.4,150,100,2,true,10,12).p1==-1);
    for(int i=0;i<40;++i)observe(down[0],std::numeric_limits<double>::infinity());
    assert(down[0].size()==40 && choose(90).p2==0 && choose(90).cores==0);
    arm="base";
    assert(choose(90).cores==1 && choose(45).cores==2);
    arm="boost";
    assert(choose(45).cores==1);
    arm="drop";
    assert(choose(45).cores==0);
}
