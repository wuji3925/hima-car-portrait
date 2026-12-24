"""Small travel charms for player controls and rewards."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from studio import *
def star():
    def layer(r,z,m):
        pts=[]
        for i in range(10):
            a=pi*.5+i*pi/5
            radius=r*(.596 if i%2 else 1.05)
            for t in [-.076,.076]:
                factor=(.947 if i%2==0 else 1.054)
                pts.append((radius*cos(a+t)*factor,radius*sin(a+t)*factor-.035))
        slab(pts,z,.161,m,.065)
    layer(1.014,0,'d8670c')
    layer(.976,.136,'ffac0f')
    layer(.842,.232,mat('ffda20',.28,.08,.24))
    with place(-.136,.423,.328,rz=-31):ball(0,0,0,.041,.154,.022,'fff9bc')
    bead(-.498,.128,.329,.062,'fff9bc')
def notebook():
    with place(0,-.015,0,rx=13,ry=-14,rz=-9):
        rr(0,-.014,0,1.56,1.654,.287,.244,'a23b16',.114)
        rr(0,.032,.116,1.489,1.495,.28,.208,'ffcc75',.117)
        rr(0,.047,.216,1.554,1.517,.177,.188,'fff9df',.074)
        rr(0,.488,.258,1.611,.659,.152,.17,'fa3728',.057)
        for x in [-.46,.46]:
            disc(x,.514,.358,.126,.066,'c42116')
            with place(x,.721,.235,ry=90):ring(0,0,0,.257,.067,INK)
        with place(0,-.236,.346,s=.479):star()
def roadmap():
    with place(0,-.072,0,rx=8,ry=8,rz=11):
        for n in [-1,0,1]:
            with place(n*.592,0,0,ry=-n*13):
                rr(0,0,0,.636,1.507,.116,.081,'d68b37',.043)
                rr(0,.055,.071,.626,1.499,.113,.065,'ffe5a7',.038)
                rr(0,.042,.139,.573,1.268,.077,.051,['6dbb52','95d850','4fb9da'][n+1],.029)
        wire([(-.75,-.367,.277),(-.354,-.282,.211),(-.078,-.468,.212),(.464,-.484,.301)],.061,CREAM)
        with place(.235,.349,.404,rz=-16,ry=-12,s=1.084):
            disc(0,0,0,.397,.24,'ab3022',.107)
            disc(0,0,.104,.388,.223,RED,.088)
            slab([(-.35,-.145),(-.036,-.656),(.041,-.656),(.35,-.145)],.065,.238,RED,.037)
            disc(0,0,.219,.171,.08,'fff5ce',.023)
def bulb():
    ball(0,.157,.0,.613,.641,.516,'ff9d00')
    ball(0,.211,.076,.568,.578,.508,mat('ffe322',.26,0,.17))
    for i in range(3):
        rr(0,-.416-.137*i,.15,.585-i*.068,.191,.214,.095,'7289ad' if i==1 else 'cbeaff',.083)
    disc(0,-.812,.12,.113,.071,COAL)
    with place(-.244,.476,.509,rz=-34):ball(0,0,0,.076,.154,.055,glint)
    wire([(-.142,-.358,.391),(-.226,-.025,.581),(-.008,-.122,.582),(.218,-.02,.573),(.148,-.333,.411)],.041,'ffa011')
    for a in [-86,-48,0,48,86]:
        with place(0,.149,.018,rz=a):rr(0,.817,0,.084,.227,.095,.041,'fffbdc')
def hand():
    with place(.074,-.11,0,rz=24):
        for z,b,col in [(-.118,.072,'432d39'),(0,0,'fff4d7')]:
            with place(0,0,z):
                rr(0,-.151,0,.978+b,.878+b,.214,.342,col,.091)
                for i,(x,high) in enumerate([(-.354,1.024),(-.103,.507),(.139,.419),(.36,.275)]):
                    rr(x,(high-.238)/2,0,.267+b,high+.238+b,.221,.126,col,.092)
                with place(-.51,-.182,.006,rz=38):
                    rr(0,0,0,.294+b,.826+b,.254,.146,col,.102)
                rr(.017,-.623,0,.712+b,.39+b,.206,.115,col,.082)
        rr(.017,-.652,.107,.741,.324,.183,.116,'31b8dc',.082)
        rr(.017,-.688,.159,.641,.125,.139,.053,SEA,.052)
if __name__=='__main__':
    for name,method,span in [('star',star,2.14),('map',roadmap,2.415),('day',notebook,2.39),('hint',bulb,2.209),('hand',hand,2.338)]:
        method()
        render(name,(300,300),span)
