// Port of the ESP32 firmware's SAFE/WARN/BLOCK logic, so the UI works without the backend.
const C={WW:15,WB:30,WRISE:5,GW:1000,GB:5000,WARMUP:10000,GHOLD:30000,RWIN:120000,REV:3,ANIMAL:30000,TW:90,TA:120,ROR:8,RORMIN:60,SW:15,SA:35,DRAIN:100,SHORT:2000,DHOLD:30000,BLOW:12.4,BNO:12.0,PRED:120,CRANK:1500,CONFIRM:5000};
const SEV=['SAFE','WARN','BLOCK'];
function soc(v){const V=[11.89,12.06,12.24,12.45,12.65],P=[0,25,50,75,100];if(v<=V[0])return 0;if(v>=V[4])return 100;for(let i=0;i<4;i++)if(v<=V[i+1])return P[i]+(v-V[i])/(V[i+1]-V[i])*(P[i+1]-P[i]);return 100;}
function makeSim(emitRaw,clock){
  let S;const emit=e=>emitRaw(Object.assign({type:'event',t_ms:Math.round(clock()-S.t0),state:SEV[S.overall]},e));
  const inp={depth:0,intake:false,crit:false,aux:false,gas:0,temp:20,smoke:0,batt:12.7,current:0};
  const trend=()=>({v:[],t:[],last:-1e9,rate:0});
  function reset(){S={t0:clock(),motion:[],lastMotion:-1e9,anyMotion:false,waterL:false,critL:false,fireL:false,gasB:false,gasClear:0,drainSince:0,drain:false,short:false,
    wT:trend(),tT:trend(),bT:trend(),overall:0,prev:0,reason:'All clear',prevReason:'',corrPrev:'',first:true,cranking:false,crankAt:0,pending:false,confirmAt:0,corrNo:false,ttf:-1,
    mods:{water:[0,''],rodent:[0,''],gas:[0,''],fire:[0,''],battery:[0,''],crosscheck:[0,'']}};emit({event:'BOOT',detail:'Engine Bay Guardian twin (simulated)'});}
  const now=()=>clock()-S.t0;
  function push(tr,v,t){if(tr.v.length&&t-tr.last<5000)return;tr.v.push(v);tr.t.push(t);if(tr.v.length>7){tr.v.shift();tr.t.shift();}tr.last=t;const n=tr.v.length;if(n>=2){const dt=(tr.t[n-1]-tr.t[0])/60000;tr.rate=dt>0?(tr.v[n-1]-tr.v[0])/dt:0;}}
  function falling(tr,cur){const n=tr.v.length;if(n<4||cur>tr.v[n-1]+.005)return false;for(let i=1;i<n;i++)if(tr.v[i]>tr.v[i-1]+.005)return false;return true;}
  function sensors(){const t=now();push(S.wT,inp.depth,t);push(S.tT,inp.temp,t);push(S.bT,inp.batt,t);
    S.ttf=(S.bT.rate<-0.02&&inp.batt>C.BNO&&falling(S.bT,inp.batt))?(inp.batt-C.BNO)/(-S.bT.rate):-1;
    if(!S.cranking){S.short=inp.current>=C.SHORT;if(inp.current>=C.DRAIN){if(!S.drainSince)S.drainSince=t||1;S.drain=t-S.drainSince>=C.DHOLD;}else{S.drainSince=0;S.drain=false;}}}
  const win=()=>S.motion.filter(m=>now()-m<=C.RWIN).length;
  function water(){if(inp.intake||inp.depth>=C.WB)S.waterL=true;if(S.waterL){if(inp.intake)return[2,'Water at air intake'];if(inp.depth>=C.WB)return[2,'Water near intake level'];return[2,'Flood exposure: inspect intake'];}
    if(inp.depth>=C.WW)return[1,'Water at underbody'];if(S.wT.rate>=C.WRISE&&inp.depth>2)return[1,'Water rising fast'];return[0,''];}
  function rodent(){if(inp.crit)S.critL=true;if(S.critL)return[2,inp.crit?'Critical wiring cut':'Wiring was cut: service'];if(inp.aux)return[1,'Aux wiring damaged'];
    if(S.anyMotion&&now()-S.lastMotion<=C.ANIMAL)return[1,'Animal may be in bay'];if(win()>=C.REV)return[1,'Rodent activity in bay'];return[0,''];}
  function gas(){const t=now();if(t<C.WARMUP)return[1,'Gas sensor warming up'];
    if(inp.gas>=C.GB){S.gasB=true;S.gasClear=0;}else if(S.gasB){if(inp.gas<C.GW){if(!S.gasClear)S.gasClear=t;if(t-S.gasClear>=C.GHOLD){S.gasB=false;emit({event:'GAS_CLEARED',detail:'Gas below warn level for hold time'});}}else S.gasClear=0;}
    if(S.gasB)return[2,inp.gas>=C.GB?'Fuel gas leak detected':'Gas clearing: wait'];if(inp.gas>=C.GW)return[1,'Gas traces detected'];return[0,''];}
  function fire(){let c='';if(S.short)c='Short circuit: fire risk';else if(inp.smoke>=C.SA)c='Smoke in engine bay';else if(inp.temp>=C.TA)c='Engine bay overheating';else if(S.tT.rate>=C.ROR&&inp.temp>=C.RORMIN)c='Temp rising fast: fire?';
    if(c){if(!S.fireL)emit({event:'FIRE_ALERT',detail:c});S.fireL=true;return[2,c];}if(S.fireL)return[2,'Fire alert: inspect bay'];if(inp.temp>=C.TW)return[1,'Engine bay very hot'];if(inp.smoke>=C.SW)return[1,'Smoke traces in bay'];return[0,''];}
  function batt(){if(S.drain)return[1,'Abnormal battery drain'];if(inp.batt<C.BNO)return[1,'Battery may not start'];
    if(S.ttf>=0&&S.ttf<=C.PRED)return[1,S.ttf<1?'Battery flat in <1 min':'Battery flat in ~'+Math.floor(S.ttf)+' min'];if(inp.batt<C.BLOW)return[1,'Battery low: '+Math.floor(soc(inp.batt))+'%'];return[0,''];}
  function corr(){const rs=win()>0||inp.aux||inp.crit,ac=S.drain||S.short;S.corrNo=false;
    if(inp.smoke>=C.SW&&ac){S.corrNo=true;return[2,'Smoke + current: electrical fire'];}if(now()>=C.WARMUP&&inp.gas>=C.GW&&rs){S.corrNo=true;return[2,'Rodent + gas: fuel line bitten?'];}
    if(ac&&rs){S.corrNo=true;return[2,'Rodent + current: chewed wire?'];}if(inp.depth>=C.WW&&ac)return[1,'Water + drain: wet electrics'];return[0,''];}
  function decide(){const m={water:water(),rodent:rodent(),gas:gas(),fire:fire(),battery:batt(),crosscheck:corr()};S.mods=m;
    if(m.crosscheck[1]!==S.corrPrev){if(m.crosscheck[1])emit({event:'DIAGNOSIS',detail:m.crosscheck[1]});S.corrPrev=m.crosscheck[1];}
    let o=0,r='All clear';for(const k of['fire','crosscheck','gas','water','rodent','battery'])if(m[k][0]>o){o=m[k][0];r=m[k][1];}S.overall=o;S.reason=r;
    if(S.first||o!==S.prev){emit({event:'STATE_CHANGE',detail:SEV[S.prev]+' -> '+SEV[o]+': '+r});S.prev=o;S.first=false;}else if(r!==S.prevReason)emit({event:'REASON_CHANGE',detail:r});S.prevReason=r;}
  const danger=()=>S.mods.fire[0]===2||S.mods.gas[0]===2||(S.mods.crosscheck[0]===2&&S.corrNo);
  function crank(mode){S.cranking=true;S.crankAt=now();emit({event:'CRANK_ALLOWED',detail:mode});return 'Cranking…';}
  function start(ov){if(S.cranking)return 'Already cranking';
    if(ov){if(danger()){emit({event:'CRANK_DENIED',detail:'Override refused: fire/gas risk'});return 'Override refused: fire or gas risk';}emit({event:'OVERRIDE_START',detail:'Driver overrode: '+S.reason});return crank('OVERRIDE');}
    if(S.overall===0)return crank('NORMAL');
    if(S.overall===1){if(S.pending&&now()-S.confirmAt<=C.CONFIRM){S.pending=false;return crank('CONFIRMED_AFTER_WARNING');}S.pending=true;S.confirmAt=now();emit({event:'START_NEEDS_CONFIRM',detail:S.reason});return 'Warning: press START again within 5 s';}
    emit({event:'CRANK_DENIED',detail:S.reason});return 'Start blocked: '+S.reason;}
  function service(){if(!S.waterL&&!S.critL&&!S.fireL)return 'Nothing to reset';let ok=false;
    if(S.waterL&&!inp.intake&&inp.depth<C.WW){S.waterL=false;ok=true;}if(S.critL&&!inp.crit){S.critL=false;ok=true;}if(S.fireL&&inp.temp<C.TW&&inp.smoke<C.SW&&!S.short){S.fireL=false;ok=true;}
    emit({event:ok?'SERVICE_RESET':'SERVICE_RESET_REFUSED',detail:ok?'Latch cleared after inspection':'Fault still present'});return ok?'Service reset OK':'Reset refused: fault still present';}
  function motion(){const t=now();S.motion.push(t);S.lastMotion=t;S.anyMotion=true;emit({event:'MOTION',detail:'Movement detected in engine bay'});}
  function tick(){sensors();decide();if(S.cranking){const d=danger();if(now()-S.crankAt>=C.CRANK||d){S.cranking=false;emit({event:d?'CRANK_ABORTED':'CRANK_END',detail:d?S.reason:''});}}if(S.pending&&(now()-S.confirmAt>C.CONFIRM||S.overall!==1))S.pending=false;}
  function status(){const m=S.mods;return{type:'status',t_ms:Math.round(now()),state:SEV[S.overall],water_depth_cm:+inp.depth.toFixed(1),water_rise_cm_min:+S.wT.rate.toFixed(1),intake_wet:inp.intake,water_sensor_fault:false,
    gas_ppm:Math.round(inp.gas),motion_events_window:win(),harness_critical:inp.crit?'CUT':'OK',harness_aux:inp.aux?'CUT':'OK',temp_c:+inp.temp.toFixed(1),temp_rise_c_min:+S.tT.rate.toFixed(1),smoke_pct:Math.round(inp.smoke),
    current_ma:Math.round(inp.current),drain_active:S.drain,short_active:S.short,battery_v:+inp.batt.toFixed(2),battery_soc_pct:Math.floor(soc(inp.batt)),battery_rate_v_min:+S.bT.rate.toFixed(3),minutes_to_flat:Math.floor(S.ttf),
    latched:{water:S.waterL,harness:S.critL,gas:S.gasB,fire:S.fireL},modules:Object.fromEntries(Object.entries(m).map(([k,v])=>[k,SEV[v[0]]])),
    module_reasons:Object.fromEntries(Object.entries(m).map(([k,v])=>[k,v[1]])),diagnosis:m.crosscheck[1],reason:S.reason,cranking:S.cranking};}
  reset();return{inp,reset,tick,status,start,service,motion};
}
export { makeSim, SEV, C };
