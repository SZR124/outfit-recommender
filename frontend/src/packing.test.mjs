import test from 'node:test';
import assert from 'node:assert/strict';
import {packingLayout} from './packing.mjs';
const make=layers=>layers.map((layer,i)=>({layer,itemId:String(i)}))
for (const layers of [
 ['inner','bottom','footwear'],
 ['outer','inner','bottom','footwear'],
 ['outer','mid','inner','bottom','footwear'],
 ['outer','mid','inner','inner','bottom','footwear'],
 ['outer','mid','inner','bottom','accessory','footwear','footwear']
]) test('non-overlapping packing slots '+layers.join(','),()=>{
  const slots=packingLayout(make(layers));assert.equal(slots.length,layers.length);
  for(const a of slots){assert.ok(a.x>=13&&a.y>=24&&a.x+a.w<=87&&a.y+a.h<=72);assert.ok(a.w>0&&a.h>0);}
  for(let i=0;i<slots.length;i++)for(let j=i+1;j<slots.length;j++){
    const a=slots[i],b=slots[j];assert.ok(a.x+a.w<=b.x+.001||b.x+b.w<=a.x+.001||a.y+a.h<=b.y+.001||b.y+b.h<=a.y+.001)
  }
})
test('footwear has dedicated compartment',()=>{const slots=packingLayout(make(['outer','inner','bottom','footwear']));assert.ok(slots[3].x>=70);assert.ok(slots[0].x+slots[0].w<=70)})
