import {INK_ART_RATIO} from './ink-art.mjs';
// Measured in the empty 1448x1086 case. The far and near seams are not
// parallel. Interpolate along both, then interpolate the depth at each u.
export const SCENE_WIDTH=1448, SCENE_HEIGHT=1086;
export const INSIDE_POLYGON=[{x:311,y:613},{x:843,y:513},{x:1064,y:628},{x:468,y:779}];
export const VOLUME_ART={"保暖内衣":[238,190],"冲锋衣":[244,227],"加绒裤":[244,207],"卫衣":[242,218],"厚毛衣":[245,203],"厚羽绒服":[242,216],"大衣":[247,220],"抓绒衣":[245,209],"无袖背心":[234,187],"棉服/薄羽绒服":[247,219],"牛仔外套":[244,212],"牛仔裤":[242,204],"短袖T恤":[230,187],"短裤":[248,192],"薄夹克":[244,225],"薄毛衣":[244,205],"薄长裤":[247,201],"衬衫":[243,202],"运动裤":[249,207],"针织开衫":[236,199],"长袖T恤":[235,190],"风衣":[244,220]};
const SHOE={"凉鞋":[183,125],"运动鞋":[189,137],"雪地靴":[177,165],"靴子":[173,153]};
const mix=(a,b,t)=>({x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t});
const [bl,br,fr,fl]=INSIDE_POLYGON;
const point=(u,v)=>mix(mix(bl,br,u),mix(fl,fr,u),v);
const priority={outer:0,mid:1,inner:2,bottom:3};
const rank=x=>priority[x.item.layer]??4;

export function packingLayout(items,preview=false){
 const proofPolygon=[{x:309,y:697},{x:847,y:621},{x:980,y:713},{x:421,y:805}];
 const mapPoint=preview?((u,v)=>mix(mix(proofPolygon[0],proofPolygon[1],u),mix(proofPolygon[3],proofPolygon[2],u),v)):point;
 const indexed=items.map((item,index)=>({item,index}));
 const clothes=indexed.filter(x=>x.item.layer!=='footwear').sort((a,b)=>rank(a)-rank(b));
 const shoes=indexed.filter(x=>x.item.layer==='footwear');
 const slots=Array(items.length);
 const columns=Math.min(3,clothes.length);
 const groups=Array.from({length:columns},()=>[]);
 const pants=clothes.findIndex(x=>x.item.layer==='bottom');
 if(pants!==-1)groups[columns-1].push(...clothes.splice(pants,1));
 for(const garment of clothes){
   const group=groups.filter(g=>g[0]?.item.layer!=='bottom').sort((a,b)=>a.length-b.length)[0]||groups[0];
   group.push(garment);
 }
 for(const [column,group] of groups.entries()){
  for(const [stack,{item,index}] of group.entries()){
   const proofRatio=INK_ART_RATIO;
   const [W,H]=(preview&&proofRatio[item.category])||VOLUME_ART[item.category]||[1,1];
   const aspect=W/H, factor=stack?Math.max(.62,.82-.07*(stack-1)):1;
   const centre=(column+.5)/columns;
   const local={x:centre-.497*factor/columns,y:stack?12:0,w:.994*factor/columns,h:stack?80:100};
   const l=local.x,r=l+local.w,t=local.y/100,b=(local.y+local.h)/100;
   const corners=[mapPoint(l,t),mapPoint(r,t),mapPoint(r,b),mapPoint(l,b)];
   const floor=mapPoint(centre,.50);
   // Tall knits and coats sit underneath shirts. The upper piece rises by
   // the thickness of its base. Lower edges are masked by the real rim.
   const w=Math.min(preview?335:345,(preview?780:864)/columns)*factor, h=w/aspect;
   const x=floor.x-w/2-14+column*18;
   const y=corners[3].y-h-33*stack+18;
   // Match the increasing drift to the right along the depth of the case.
   const shear=preview&&proofRatio[item.category]?0:.38+.18*centre;
   slots[index]={x,y,w,h,aspect,column,stack,shoe:false,local,corners,
    transform:[1,0,shear,1],z:10+stack*8-column};
  }
 }
 shoes.forEach(({item,index},i)=>{
   const [W,H]=(preview&&INK_ART_RATIO[item.category])||SHOE[item.category]||[1,1],aspect=W/H,cell=318/shoes.length;
   const w=Math.min(cell,292,235*aspect),h=w/aspect;
   const x=985+cell*i+(cell-w)/2,y=882-h;
   slots[index]={x,y,w,h,aspect,shoe:true,column:-1,z:100+i,transform:[1,0,0,1],
    corners:[[x,y],[x+w,y],[x+w,y+h],[x,y+h]].map(([x,y])=>({x,y}))};
 });
 return slots;
}

// Each visible garment owns an actual label and leader. A stacked base gets
// a separate lower callout that targets its exposed hem, not the shirt above.
export function annotationLayout(items,slots,preview=false){
 return items.map((item,i)=>{
  const r=slots[i];
  const above=slots.filter(a=>!a.shoe&&a.column===r.column&&a.stack>r.stack);
  if(!r.shoe&&above.length){
   const exposedY=Math.min(r.y+r.h*.90,Math.max(r.y+r.h*.85,...above.map(a=>a.y+a.h+8)));
   return {x:r.column===0?4.5:36,y:76,ax:r.column===0?15:48,ay:80,
     tx:(r.x+r.w*.43)/SCENE_WIDTH*100,ty:exposedY/SCENE_HEIGHT*100,ink:'up',under:true};
  }
  const role=r.shoe?3:item.layer==='bottom'?2:r.column;
  const [x,y,ax,ay,ink]=[[4.5,49,14,51,'forward'],[preview?61:50.4,preview?10.7:14,preview?60.4:49.9,preview?15.5:19,preview?'down':'steep'],[74,21,74,26,'down'],[57,81,66,86,'up']][role];
  return {x,y,ax,ay,ink,tx:(r.x+r.w*[.28,.44,.42,.23][role])/SCENE_WIDTH*100,
    ty:(r.y+r.h*[.36,.22,.38,.84][role])/SCENE_HEIGHT*100,under:false};
 });
}
