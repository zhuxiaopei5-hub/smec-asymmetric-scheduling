#include "decision.h"
#include <cassert>

int main(){
    using namespace edge;
    auto close=[](double x,double y){return std::abs(x-y)<1e-10;};
    assert(close(margin("adaptive",0,.3),0));
    assert(close(margin("adaptive",25,.30),.12));
    assert(close(margin("adaptive",50,.30),.24));
    assert(close(margin("adaptive",90,.60),.30));
    assert(close(margin("adaptive",90,0),0));
    assert(close(margin("queue",25,.80),.12));
    assert(close(margin("variation",0,.30),.24));
    assert(close(margin("fixed24",0,.1),.24));
    assert(close(margin("margin",0,-1),0));
    assert(close(margin("base",50,.8),0));
    arm="adaptive";
    auto choose=[](double left,int free,bool comp,double backlog){
        return decide(36,1,100,left,free,comp,10,12,backlog);
    };
    assert(choose(49,1,true,50).cores==1); // cold start
    for(int i=0;i<10;i++)observe(work[0],(i%2 ? 39 : 21));
    assert(choose(49,1,true,50).cv==-1);
    for(int i=0;i<10;i++)observe(down[0],10);
    assert(close(choose(49,1,true,50).cv,.30));
    assert(choose(49,1,true,50).cores==0);
    assert(choose(49,1,true,0).cores==1);
    assert(choose(49,2,true,50).cores==2);
    assert(choose(49,1,false,50).cores==1);
    assert(choose(0,2,false,0).cores==0);
    assert(choose(46,1,true,0).cores==1);
    assert(decide(64,1.4,150,90,1,true,10,12,50).cv==-1);
    for(int i=0;i<40;i++)observe(work[0],36);
    assert(work[0].size()==40 && choose(49,1,true,50).alpha==0);
}
