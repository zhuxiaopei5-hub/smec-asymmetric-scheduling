#include "decision.h"
#include <cassert>
int main(){
    using namespace edge;
    auto close=[](double x,double y){return std::abs(x-y)<1e-10;};
    for(bool s:{true,false}){
        assert(margin("class",50,-1,s)==0.);
        assert(margin("margin",0,.6,s)==.12);
        assert(margin("base",100,.8,s)==0.);
        assert(close(margin("adaptive",25,.30,s),.12));
        assert(close(margin("class",25,.3,s),margin("split",0,.3,s)));
        assert(close(margin("class",50,.30,s),s?.12:.24));
        assert(close(margin("class",0,.30,s),s?0.:.12));
        assert(close(margin("class",75,.60,s),s?.12:.27));
    }
    auto decide_one=[](bool s,double left,int free=1,bool busy=true) {
        return decide(s?36:64,s?1:1.4,s?100:150,left,free,busy,10,12,25);
    };
    arm="class";
    for(int i=0;i<10;++i){
        observe(work[0],i%2?39:21);
        observe(down[0],10);
    }
    assert(close(decide_one(true,49).alpha,.06));
    assert(decide_one(true,49).cores==1);
    assert(decide_one(false,88).alpha==0);
    for(int i=0;i<10;++i){
        observe(work[1],i%2?65:35);
        observe(down[1],10);
    }
    assert(close(decide_one(false,88).alpha,.18));
    assert(decide_one(false,88).cores==0);
    assert(decide_one(false,88,2).cores==2);
    assert(decide_one(false,88,1,false).cores==1);
    assert(decide_one(false,0,2,false).cores==0);
    arm="margin";
    assert(decide_one(true,49).cores==0);
    assert(decide_one(false,88).cores==1);
}
