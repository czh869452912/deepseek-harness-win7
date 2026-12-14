/** Mirror the production Python host's ordered, UTF-8 index injection. */
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {join} from 'node:path';

export async function browserCompatibilityInput(directory){
  const hash=value=>createHash('sha256').update(value).digest('hex');
  const files=[];let script='';
  for(const name of ['url.js','compat.js']){
    const path=join(directory,name),bytes=await readFile(path);
    files.push({path,sha256:hash(bytes)});
    script+=(script?'\n':'')+bytes.toString('utf8').replaceAll('\r\n','\n');
  }
  const workerPath=join(directory,'worker.js'),workerBytes=await readFile(workerPath);
  files.push({path:workerPath,sha256:hash(workerBytes)});
  const workers=workerBytes.toString('utf8').replaceAll('\r\n','\n').replace('__DSH_REALM_CODE__',JSON.stringify(script));
  const colorInputs={};
  for(const name of ['color-math.js','palette.json']){
    const path=join(directory,name),bytes=await readFile(path);
    files.push({path,sha256:hash(bytes)});
    colorInputs[name]=bytes.toString('utf8').replaceAll('\r\n','\n');
  }
  const palette=JSON.parse(colorInputs['palette.json']);
  if(palette.version!==1||palette.math!==hash(colorInputs['color-math.js']))throw Error('Stale browser palette');
  script=script.replace('/*__DSH_COLOR_MATH__*/',()=>colorInputs['color-math.js'])
    .replace('/*__DSH_COLOR_PALETTE__*/',()=>JSON.stringify(palette.rows).replaceAll('<','\\u003c'));
  script='(function(){\nconst legacy = typeof Iterator === "undefined" || '+
    'typeof Promise.withResolvers !== "function" || typeof AbortSignal.any !== "function" || '+
    'typeof Promise.try !== "function" || typeof Math.sumPrecise !== "function" || '+
    'typeof Uint8Array.fromBase64 !== "function" || typeof Uint8Array.prototype.toHex !== "function" || '+
    'typeof Uint8Array.prototype.toBase64 !== "function" || typeof Map.prototype.getOrInsertComputed !== "function" || '+
    'typeof Set.prototype.intersection !== "function" || '+
    'typeof Map.prototype.getOrInsert !== "function" || typeof ArrayBuffer.prototype.transferToFixedLength !== "function" || '+
    'typeof Array.prototype.toSorted !== "function" || '+
    '(typeof URL === "function" && new URL("dsh-resource://file/x").hostname !== "file");\n'+
    script+'\nif (legacy) {\n'+workers+'\n}\n})();';
  script+='\nif (typeof document !== "undefined" && typeof CSS !== "undefined" && !CSS.supports("anchor-name: --dsh-native")) {\n';
  for(const name of ['anchor.js','anchor-runtime.js']){
    const path=join(directory,name),bytes=await readFile(path);files.push({path,sha256:hash(bytes)});
    script+=bytes.toString('utf8').replaceAll('\r\n','\n')+'\n';
  }
  script+='}';
  return {files,script,sha256:hash(script)};
}
