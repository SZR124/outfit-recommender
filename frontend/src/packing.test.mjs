import test from 'node:test';
import assert from 'node:assert/strict';
import {packingLayout, INSIDE_POLYGON, SCENE_WIDTH, SCENE_HEIGHT} from './packing.mjs';

const rows=[
 ['inner','bottom','footwear'],
 ['outer','inner','bottom','footwear'],
 ['outer','mid','inner','bottom','footwear'],
 ['outer','mid','inner','inner','bottom','footwear'],
 ['outer','mid','inner','bottom','accessory','footwear','footwear'],
 ['outer','mid','inner','inner','inner','inner','bottom','accessory','footwear'],
 ['footwear'],
 [],
];
const names={outer:'厚羽绒服',mid:'厚毛衣',inner:'衬衫',bottom:'加绒裤',footwear:'运动鞋'};
// Convex, clockwise boundary; check every *transformed* corner, not just
// untransformed DOM left/top. This detects a garment crossing the blue rim.
function contains(point,poly){
 let signs=poly.map((a,i)=>{let b=poly[(i+1)%poly.length];return (b.x-a.x)*(point.y-a.y)-(b.y-a.y)*(point.x-a.x)});
 return signs.every(x=>x>=-1e-7)||signs.every(x=>x<=1e-7);
}
const make=layers=>layers.map((layer,i)=>({layer,itemId:String(i),category:names[layer]||'其他'}));
for(const layers of rows) test('projected packing: '+layers.join(','),()=>{
 const items=make(layers),slots=packingLayout(items);
 assert.equal(slots.length,items.length);
 slots.forEach((s,i)=>{
   assert.ok(s.w>0&&s.h>0);
   assert.ok(Math.abs(s.w/s.h-s.aspect)<1e-7,'source artifact ratio preserved');
   assert.equal(s.shoe,layers[i]==='footwear');
   assert.equal(s.corners.length,4);
   assert.equal(s.transform[2],s.shoe?0:.38+.18*((s.column+.5)/Math.min(3,items.filter(x=>x.layer!=='footwear').length)),'perspective follows measured seam');
   assert.ok(s.x>=0&&s.y>=0&&s.x+s.w<=SCENE_WIDTH&&s.y+s.h<=SCENE_HEIGHT,'visual canvas bounds');
   if(!s.shoe){assert.ok(s.y+s.h <= Math.max(...s.corners.map(p=>p.y))+19,'visual base does not float below footprint');}
   for(const point of s.corners){
     assert.ok(point.x>=0&&point.x<=SCENE_WIDTH&&point.y>=0&&point.y<=SCENE_HEIGHT);
     assert.equal(contains(point,INSIDE_POLYGON),!s.shoe,'clothing inside, footwear outside');
   }
 });
 assert.equal(new Set(slots.map(s=>s.x+','+s.y)).size,slots.length);
 const clothes=slots.filter(s=>!s.shoe);
 for(const a of clothes) for(const b of clothes){
   if(a===b||a.column===b.column)continue;
   // Distinct physical columns are disjoint before the common projection.
   assert.ok(a.local.x+a.local.w<=b.local.x || b.local.x+b.local.w<=a.local.x);
 }
});
test('a larger folded layer forms a stack with fully visible rear edge',()=>{
 const slots=packingLayout(make(['outer','mid','inner','bottom','footwear']));
 const coat=slots[0],shirt=slots[2];
 assert.equal(coat.column,shirt.column);
 assert.ok(shirt.z>coat.z);
 assert.ok(shirt.local.y>coat.local.y+8);
 assert.ok(shirt.local.y<coat.local.y+coat.local.h);
 assert.ok(shirt.local.x+shirt.local.w/2 <= coat.local.x+coat.local.w/2,'stacked garment is centered within its own base compartment');
 assert.ok(shirt.w<coat.w*.83,'outer garment retains substantial visible volume');
});
test('ink preview uses original ratios and calibrated suitcase opening',()=>{
 const items=[{layer:'mid',category:'薄毛衣'},{layer:'inner',category:'衬衫'},{layer:'bottom',category:'牛仔裤'},{layer:'footwear',category:'运动鞋'}];
 const slots=packingLayout(items,true); const opening=[{x:309,y:697},{x:847,y:621},{x:980,y:713},{x:421,y:805}];
 assert.equal(slots[0].aspect,1228/894);assert.equal(slots[1].aspect,1248/915);
 assert.equal(slots[0].transform[2],0);assert.equal(slots[1].transform[2],0);
 for(const s of slots.filter(s=>!s.shoe)) for(const p of s.corners) assert.ok(contains(p,opening));
});
test('approved ink art uses its true painted perspective for every packed category',async()=>{
 const {INK_ART_RATIO}=await import('./ink-art.mjs');
 assert.equal(Object.keys(INK_ART_RATIO).length,26);
 for(const [category,dimensions] of Object.entries(INK_ART_RATIO)){
   const layer=['凉鞋','运动鞋','靴子','雪地靴'].includes(category)?'footwear':'inner';
   const [slot]=packingLayout([{layer,category}],true);
   assert.equal(slot.aspect,dimensions[0]/dimensions[1],category);
   assert.equal(slot.transform[2],0,category);
 }
});

test('the five-piece winter look annotates the visible lower garment as well as the shirt above it', async()=>{
 const {annotationLayout}=await import('./packing.mjs');
 assert.equal(typeof annotationLayout,'function','every packed piece needs an annotation');
 const items=[{layer:'outer',category:'厚羽绒服'},{layer:'mid',category:'抓绒衣'},{layer:'inner',category:'衬衫'},{layer:'bottom',category:'加绒裤'},{layer:'footwear',category:'靴子'}];
 const slots=packingLayout(items,true), labels=annotationLayout(items,slots,true);
 assert.equal(labels.length,items.length);
 assert.equal(new Set(labels.map(l=>`${l.x},${l.y}`)).size,items.length,'no stacked labels share a location');
 const under=labels[0], top=slots[2], base=slots[0];
 assert.equal(under.under,true);
 assert.ok(under.ty*SCENE_HEIGHT/100>top.y+top.h,'arrow points to exposed lower edge rather than top shirt');
 assert.ok(under.ty*SCENE_HEIGHT/100<base.y+base.h,'arrow remains within underlying garment');
 assert.ok(under.tx*SCENE_WIDTH/100>base.x&&under.tx*SCENE_WIDTH/100<base.x+base.w);
 assert.equal(under.ink,'up');assert.ok(under.ax<under.tx&&under.ay>under.ty);
});
