'use strict';
(function(root){
  function performance(values){
    if(!Array.isArray(values)||values.length<2||values.some(v=>!Number.isFinite(v)||v<=0))return {totalReturn:null,volatility:null,maxDrawdown:null,observations:0};
    let peak=values[0],drawdown=0;
    const returns=[];
    values.forEach((value,i)=>{peak=Math.max(peak,value);drawdown=Math.min(drawdown,value/peak-1);if(i)returns.push(value/values[i-1]-1);});
    const mean=returns.reduce((a,b)=>a+b,0)/returns.length;
    const variance=returns.length>=20?returns.reduce((a,b)=>a+(b-mean)**2,0)/(returns.length-1):null;
    return {totalReturn:values.at(-1)/values[0]-1,volatility:variance==null?null:Math.sqrt(variance*252),maxDrawdown:drawdown,observations:returns.length};
  }
  const api={performance};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.X10WorkspaceMath=api;
})(typeof window!=='undefined'?window:globalThis);
