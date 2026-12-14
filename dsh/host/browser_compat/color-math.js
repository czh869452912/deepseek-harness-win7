function splitTop(value){
 let depth=0,start=0,rows=[];
 for(let index=0;index<value.length;index++){
  if(value[index]==='(')depth++;else if(value[index]===')')depth--;
  else if(value[index]===','&&depth===0){rows.push(value.slice(start,index).trim());start=index+1;}
  if(depth<0)throw new TypeError('Unbalanced color expression');
 }
 if(depth)throw new TypeError('Unbalanced color expression');
 rows.push(value.slice(start).trim());return rows;
}
function mix(value,variables,seen=new Set()){
 value=value.trim();
 if(!value){const error=new TypeError('Unset custom color');error.cssInvalid=true;throw error;}
 if(value.startsWith('var(')&&value.endsWith(')')){
  const parts=splitTop(value.slice(4,-1)),key=parts[0];
  if(seen.has(key))throw new TypeError('Cyclic custom color');
  const next=variables[key]?.trim()?variables[key]:parts[1];if(next===undefined){const error=new TypeError('Missing custom color '+key);error.cssInvalid=true;throw error;}
  return mix(next,variables,new Set([...seen,key]));
 }
 if(value.startsWith('color-mix(')&&value.endsWith(')')){
  const args=splitTop(value.slice(10,-1));if(args.length!==3||args[0]!=='in srgb')throw new TypeError('Only two sRGB colors supported by this host adapter');
  const entries=args.slice(1).map(part=>{
    const match=part.match(/(?:\s+|(?<=\)))([+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))%$/);
    return {color:mix(match?part.slice(0,match.index):part,variables,seen),percent:match?Number(match[1])/100:null};
  });
  let [p,q]=entries.map(row=>row.percent);
  if(p===null&&q===null)p=q=.5;else if(p===null)p=1-q;else if(q===null)q=1-p;
  if(p<0||q<0||p>1||q>1||p+q<=0)throw new TypeError('Invalid mix percentage');
  const sum=p+q,multiplier=Math.min(sum,1);p/=sum;q/=sum;
  const [a,b]=entries.map(row=>row.color),alpha=a[3]*p+b[3]*q;
  return [...a.slice(0,3).map((component,index)=>alpha?(component*a[3]*p+b[index]*b[3]*q)/alpha:0),alpha*multiplier];
 }
 if(/^transparent$/i.test(value))return [0,0,0,0];
 if(/^white$/i.test(value))return [1,1,1,1];
 if(/^black$/i.test(value))return [0,0,0,1];
 if(/^#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/i.test(value)){
  const hex=value.length<=5?[...value.slice(1)].map(digit=>digit+digit):value.slice(1).match(/../g);
  const channels=hex.map(pair=>parseInt(pair,16)/255);
  if(channels.length===3)channels.push(1);
  return channels;
 }
 const rgb=value.match(/^rgba?\(([^)]+)\)$/);if(rgb){const parts=rgb[1].split(',').map(Number);if(parts.length===3)parts.push(1);if(parts.length!==4||parts.some(v=>!Number.isFinite(v)))throw new TypeError('Invalid color');return [...parts.slice(0,3).map(v=>v/255),parts[3]];}
 throw new TypeError('Unobserved color syntax '+value);
}
function rgba(color){return `rgba(${color.slice(0,3).map(v=>(v*255).toFixed(8)).join(',')},${color[3].toFixed(8)})`;}
