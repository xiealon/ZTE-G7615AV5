import re,subprocess,sys,os,tempfile
src=open(os.path.join(sys.argv[1],'drivers/net/ethernet/zte/zx279133-pon.c'),encoding='utf8').read()
def func(n):
    m=re.search(r"^(?:static )?(?:inline )?(?:u8|int|u16|u32|bool|void)\s%s\([^;{}]*\)\n\{.*?^\}\n"%n,src,re.M|re.S)
    return m.group(0) if m else ''
names="zx279133_pon_gpon_set_ben_polarity zx279133_pon_gpon_set_tx_enable zx279133_pon_calc_gpon_omci_crc32 zx279133_pon_ingest_omci_frame zx279133_pon_send_ack zx279133_pon_set_eqd zx279133_pon_set_profile zx279133_pon_poll_xgmac zx279133_pon_gpon_set_eqd zx279133_pon_gpon_send_ack zx279133_pon_poll_gpon_epon".split()
code=''.join(func(n) for n in names)
assert all(func(n) for n in names[1:])
arrays={'pon_sn':'u8 pon_sn[20]','pon_sn_bytes':'u8 pon_sn_bytes[8]','pon_tag':'u8 pon_tag[8]','gpon_aes_key':'u8 gpon_aes_key[16]','ploam_alloc_ids':'u16 ploam_alloc_ids[15]',
'gpon_aes_ports':'unsigned long gpon_aes_ports[64]','gpon_gem_hw':'unsigned long gpon_gem_hw[64]','eth':'struct E *eth','ndev':'void *ndev','rx_ring':'struct zx279133_pon_rx_slot *rx_ring','ranging_deadline':'unsigned long ranging_deadline','next_o5_wd_jiffies':'unsigned long next_o5_wd_jiffies','epon_silence_until':'unsigned long epon_silence_until','epon_stall_since_jiffies':'unsigned long epon_stall_since_jiffies','epon_last_rand_jiffies':'unsigned long epon_last_rand_jiffies'}
for k in 'pon_base pon_serdes_base topcrm_base'.split(): arrays[k]='unsigned char *%s'%k
for k in 'omci_ik prev_omci_ik pending_omci_ik alt_omci_ik ploam_ik alt_ploam_ik alt_ploam_ik_init kek alt_kek'.split(): arrays[k]='u8 %s[16]'%k
for k in 'pon_regid_bytes alt_regid_bytes'.split(): arrays[k]='u8 %s[36]'%k
f=set(re.findall(r'pon->(\w+)',code))|{'pon_onu_state','pon_onu_id','pon_mode','ranging_deadline','pon_eqd','gpon_ben_polarity_high','has_aux_gpon_bob','ranging_timeouts','rx_head'}
struct='struct E{int hardware_prepared;};struct zx279133_pon_rx_slot{u16 len;u8 data[2048];};struct zx279133_pon{'+''.join((arrays.get(x) or 'u32 '+x)+';' for x in sorted(f))+'};\n'
known=set(names)
calls=set(re.findall(r'\b(zx279133_\w+)\(',code))-known
PRE=r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
typedef uint8_t u8;typedef uint16_t u16;typedef uint32_t u32;typedef uint64_t u64;typedef unsigned int uint;
#define __iomem
#define BIT(n) (1U<<(n))
#define HZ 100
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define min_t(t,a,b) ((t)(a)<(t)(b)?(t)(a):(t)(b))
#define unlikely(x) (x)
#define spin_lock_bh(x) ((void)0)
#define spin_unlock_bh(x) ((void)0)
#define spin_lock_irqsave(x,f) ((void)(f))
#define spin_unlock_irqrestore(x,f) ((void)(f))
#define udelay(x) ((void)0)
#define dev_info(...) ((void)0)
#define dev_dbg(...) ((void)0)
#define dev_warn_ratelimited(...) ((void)0)
#define dev_info_ratelimited(...) ((void)0)
#define __set_bit(n,p) ((void)0)
#define __clear_bit(n,p) ((void)0)
#define memzero_explicit(p,n) memset(p,0,n)
#define get_random_bytes(p,n) memset(p,7,n)
#define get_random_u32_below(n) ((n)/2)
#define netif_running(x) 1
#define atomic_read(x) 0
#define __ffs(x) __builtin_ctz(x)
static unsigned long jiffies=1000;
#define msecs_to_jiffies(x) ((x)/10)
#define time_after_eq(a,b) ((long)((a)-(b))>=0)
#define EPON_1 0
enum{ZTE_PON_MODE_EPON=1,ZTE_PON_MODE_10GEPON_ASYM,ZTE_PON_MODE_10GEPON_SYM,ZTE_PON_MODE_GPON,ZTE_PON_MODE_XGPON,ZTE_PON_MODE_XGSPON};
#define ZTE_PON_OMCI_MAX_PDU 1980U
#define ZX279133_PON_RX_RING_SIZE 64
#define ZX279133_PON_TX_IDLE 0
static u32 get_unaligned_be32(const u8*p){return (u32)p[0]<<24|p[1]<<16|p[2]<<8|p[3];}
static u16 get_unaligned_be16(const u8*p){return p[0]<<8|p[1];}
static void put_unaligned_be32(u32 v,u8*p){p[0]=v>>24;p[1]=v>>16;p[2]=v>>8;p[3]=v;}
static void put_unaligned_be16(u16 v,u8*p){p[0]=v>>8;p[1]=v;}
static u32 crc32_be(u32 c,const u8*p,size_t n){while(n--){c^=(u32)*p++<<24;for(int i=0;i<8;i++)c=c<<1^((c>>31)?0x04c11db7:0);}return c;}
static u32 g_zte_pon_waitq,zx279133_omcc_gem_id,zx279133_tx_pon_control,epon_stall_recovery;
#define PSZ 0x300000
static u32 regs[PSZ/4];static unsigned char sds,*B;
static u8 fifo[16][48];static int fh,ft;static bool xg;static u32 wr_5a[0];
static u32 readl(const void*p){size_t o=(const unsigned char*)p-B;
 if(p==(void*)(&sds+0xe4))return 2;
 if(o==0x84094)return fh<ft;if(o==0x84084)return get_unaligned_be32(fifo[fh]);if(o==0x84088)return get_unaligned_be32(fifo[fh]+4);if(o==0x8408c)return get_unaligned_be32(fifo[fh]+8);
 if(o==0x5851c)return fh<ft;if(o>=0x58520&&o<0x58550)return get_unaligned_be32(fifo[fh]+(o-0x58520));
 if(o==0x84014||o==0x80000||o==0x58010)return 0;
 return regs[o/4];}
static void writel(u32 v,void*p){size_t o=(unsigned char*)p-B;if(o==0x84094||o==0x5851c){fh++;return;}regs[o/4]=v;}
'''
STUBS={
'zx279133_pon_set_state':'static void zx279133_pon_set_state(struct zx279133_pon*p,u8 s,u16 id){p->pon_onu_state=s;p->pon_onu_id=id;if(p->pon_mode==ZTE_PON_MODE_GPON)regs[0x94000/4]=(id&0xff)<<16|s;}',
'zx279133_pon_reset_activation':'static int resets;static void zx279133_pon_reset_activation(struct zx279133_pon*p){resets++;p->ranging_deadline=0;zx279133_pon_set_state(p,p->emergency_stop?7:1,0x3ff);}',
'zx279133_pon_activation_allowed':'#define zx279133_pon_activation_allowed(p) 1',
'zx279133_pon_ds_synced':'#define zx279133_pon_ds_synced(...) 1',
'zx279133_pon_calc_ploam_mic':'static void zx279133_pon_calc_ploam_mic(const u8*m,u8 d,u8*o){memset(o,0x5a,8);}',
'zx279133_pon_mode_is_epon':'#define zx279133_pon_mode_is_epon(m) ((m)<ZTE_PON_MODE_GPON)',
'zx279133_pon_get_omcc_gem_id':'#define zx279133_pon_get_omcc_gem_id(p) 5000',
'zx279133_pon_gem_in_flows':'#define zx279133_pon_gem_in_flows(...) 0','zx279133_pon_gem_entry':'#define zx279133_pon_gem_entry(...) 0',
'zx279133_pon_max_data_tconts':'#define zx279133_pon_max_data_tconts(m) 7U',
'zx279133_pon_send_ploam':'static u8 tx[48];static int ntx;static void zx279133_pon_send_ploam(struct zx279133_pon*p,u8*m){memcpy(tx,m,48);ntx++;}',
'zx279133_pon_gpon_send_ploam_rep':'static u8 gtx[10];static int gn;static void zx279133_pon_gpon_send_ploam_rep(struct zx279133_pon*p,u8 id,u8 m,const u8*c,u8 r){memcpy(gtx,c,10);gn++;}',
'zx279133_pon_epon_read_assigned_llid':'#define zx279133_pon_epon_read_assigned_llid(...) 0',
}
order=['zx279133_pon_set_state','zx279133_pon_reset_activation']
st=''.join(STUBS.get(c,'#define %s(...) ((void)0)'%c)+'\n' for c in order+sorted(calls-set(order)))
for n,s in STUBS.items():
    if n not in calls and n not in order: st+=s+'\n'
POST=r'''
static struct zx279133_pon P,*pon=&P;static struct E e;static int bad;
#define CK(x) do{int ck_=!!(x);printf("%s %s\n",ck_?"ok  ":"FAIL",#x);bad+=!ck_;}while(0)
static void g(u8 dst,u8 id,const u8*c){fifo[ft][0]=dst;fifo[ft][1]=id;memcpy(fifo[ft]+2,c,10);ft++;}
static void run(int j){while(j>0){fh=fh==ft?(ft=0):fh;zx279133_pon_poll_gpon_epon(pon);jiffies+=5;j-=5;}}
static void x(u16 to,u8 id,u8 seq,const u8*c,int n){u8*m=fifo[ft++];memset(m,0,48);put_unaligned_be16(to,m);m[2]=id;m[3]=seq;memcpy(m+4,c,n);memset(m+40,0x5a,8);}
static void xp(void){zx279133_pon_poll_xgmac(pon);fh=ft=0;}
static void init(int mode){memset(&P,0,sizeof P);memset(regs,0,sizeof regs);fh=ft=0;P.eth=&e;P.pon_base=B;P.pon_serdes_base=&sds;P.pon_mode=mode;P.pon_initialized=1;P.pon_onu_id=0x3ff;P.pon_onu_state=1;memcpy(P.pon_sn,"ZTEG12345678",12);memcpy(P.pon_sn_bytes,"ZTEG\x12\x34\x56\x78",8);resets=0;P.tx_enabled=1;}
int main(void){
 static struct zx279133_pon_rx_slot ring[64];
 u8 ov[10]={32,0,0,0xaa,0xab,0x59,0x83,0},as[10]={7,'Z','T','E','G',0x12,0x34,0x56,0x78},rt[10]={0,0,1,0,0},z[10]={0};
 B=malloc(PSZ);
 puts("-- GPON TO1");init(ZTE_PON_MODE_GPON);run(50000);
 CK(P.pon_onu_state==2&&!resets&&"no overhead: O2 for ever");
 g(255,1,ov);run(5);CK(P.pon_onu_state==3);
 run(900);g(255,1,ov);run(5);CK(P.pon_onu_state==3&&!resets&&"9 s in O3");
 g(255,3,as);run(5);CK(P.pon_onu_state==4&&P.pon_onu_id==7);
 run(80);CK(P.pon_onu_state==4&&!resets);run(20);CK(resets==1&&"one deadline over O3 and O4");
 run(10);CK(P.pon_onu_state==2);run(50000);CK(resets==1&&P.pon_onu_state==2);
 g(255,1,ov);run(5);run(990);g(255,3,as);g(7,4,rt);run(5);CK(P.pon_onu_state==5&&resets==1&&"assigned and ranged in the last poll");
 run(500000);CK(P.pon_onu_state==5&&resets==1&&P.ranging_deadline==0&&"O5 waits for the LOID for ever");
 g(7,5,z);run(10);CK(P.pon_onu_state==2&&resets==2&&"deactivated");run(50000);CK(resets==2);
 g(255,1,ov);run(100);z[0]=255;memcpy(z+1,P.pon_sn_bytes,8);g(255,6,z);run(5);CK(P.pon_onu_state==7&&P.emergency_stop);{int rr=resets;run(5000);printf("st %d resets %d %d\n",P.pon_onu_state,resets,rr);CK(P.pon_onu_state==7&&resets==rr&&"O7 stays");}
 memset(z,0,10);
 puts("-- key switching ack");init(ZTE_PON_MODE_GPON);g(255,1,ov);g(255,3,as);g(7,4,rt);run(10);run(10);CK(P.pon_onu_state==5);gn=0;g(255,0x13,z);run(5);CK(gn==1&&gtx[0]==0x13&&gtx[1]==7&&gtx[2]==0x13);
 gn=0;g(7,0x13,z);run(5);CK(gn==1&&gtx[1]==7);
 puts("-- BEN polarity");
 for(int k=0;k<8;k++){init(ZTE_PON_MODE_GPON);P.has_aux_gpon_bob=k&1;P.gpon_ben_polarity_high=!!(k&2);P.is_zx279132=!!(k&4);regs[0x980ec/4]=0xf0|(k&1);zx279133_pon_gpon_set_tx_enable(pon,true);u32 a=regs[0x980ec/4];
  printf("aux %d high %d 132 %d -> %d\n",k&1,!!(k&2),!!(k&4),a&1);bad+=(a&1)!=!((k&1)&&!(k&2))||(a&~1U)!=0xf0;}
 puts("-- XG");
 for(int xgs=0;xgs<2;xgs++){u8 p[36]={0};u32 b0;
  init(xgs?ZTE_PON_MODE_XGSPON:ZTE_PON_MODE_XGPON);
  p[1]=1;p[2]=4;p[11]=4;p[12]=9;memcpy(p+21,"ZTEGPONT",8);
  p[0]=1|(xgs?0:4);xp();x(0x3ff,1,1,p,36);xp();CK(!regs[0x59894/4]&&!P.pon_tag[0]&&P.pon_onu_state==3&&"other rate");
  p[0]=1|(xgs?4:0);x(0x3ff,1,1,p,36);xp();b0=regs[0x59894/4];CK(b0==0x90404&&P.pon_tag[0]=='Z');
  P.pon_onu_state=5;P.pon_onu_id=9;ntx=0;x(9,1,33,p,36);xp();CK(ntx==1&&tx[3]==33&&tx[4]==0);
  p[0]^=4;p[12]=1;ntx=0;x(9,1,34,p,36);xp();CK(ntx==1&&tx[3]==34&&tx[4]==4&&regs[0x59894/4]==b0);ntx=0;x(0x3ff,1,35,p,36);xp();CK(!ntx&&regs[0x59894/4]==b0);
  u8 d[5]={1,0,0,0x40,0};ntx=0;x(9,4,1,d,5);xp();CK(P.pon_eqd==0x4000&&ntx==1);
  d[3]=0;d[4]=0x10;d[0]=0;ntx=0;x(0x3ff,4,1,d,5);xp();CK(P.pon_eqd==0x4010&&!ntx);d[0]=2;x(0x3ff,4,1,d,5);xp();CK(P.pon_eqd==0x4000&&!ntx);
  d[0]=1;x(0x3ff,4,1,d,5);xp();CK(P.pon_eqd==0x4000);d[0]=0;x(0x3ff,4,1,d,5);fifo[0][40]=0;xp();CK(P.pon_eqd==0x4000&&"bad MIC");
  P.pon_onu_state=4;P.ranging_deadline=jiffies+500;x(0x3ff,4,1,d,5);xp();CK(P.pon_eqd==0x4000&&P.pon_onu_state==4);}
 puts("-- OMCI CRC");for(int m=ZTE_PON_MODE_GPON;m<=ZTE_PON_MODE_XGPON;m++){u8 fr[48]={0x80,1,0x49,0x0a};init(m);P.rx_ring=ring;put_unaligned_be32(~crc32_be(~0U,fr,44),fr+44);
  CK(zx279133_pon_ingest_omci_frame(pon,fr,48,true)&&P.rx_count==1);fr[47]^=1;bool r=zx279133_pon_ingest_omci_frame(pon,fr,48,true);CK(r==(m!=ZTE_PON_MODE_GPON)&&P.rx_count==1+(m!=ZTE_PON_MODE_GPON));}
 puts(bad?"FAILED":"PASSED");return !!bad;}
'''
d=tempfile.mkdtemp();open(d+'/t.c','w').write(PRE+struct+st+code+POST)
r=subprocess.run(['cc','-w','-g','-fsanitize=undefined','-o',d+'/t',d+'/t.c'],capture_output=True,text=True)
if r.returncode: print(r.stderr[:4000]); sys.exit(1)
sys.exit(subprocess.run([d+'/t']).returncode)
