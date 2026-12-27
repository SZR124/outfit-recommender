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
]) test('layered packing slots '+layers.join(','),()=>{
  const slots=packingLayout(make(layers));assert.equal(slots.length,layers.length);
  slots.forEach((a,i)=>{
    assert.ok(a.x>=0&&a.x+a.w<=100&&a.y>=24&&a.y+a.h<=100);
    assert.equal(a.y>=70,layers[i]==='footwear');
    assert.ok(a.w>0&&a.h>0);
  });
  assert.equal(new Set(slots.map(a=>a.x+','+a.y)).size,slots.length);
})
test('front folds cover back hems',()=>{
  const [shirt,coat,pants,knit]=packingLayout(make(['inner','outer','bottom','mid']));
  assert.ok(shirt.y>coat.y && shirt.y<coat.y+coat.h && shirt.z>coat.z);
  assert.ok(pants.z>knit.z);
})
