// Percentages on a 790 × 861 artboard. Rows overlap intentionally:
// the foreground fold covers the hem behind it, never the collar.
export function packingLayout(items){
  const priority=['outer','mid','inner','bottom','accessory'];
  const all=items.map(({layer},index)=>({index,layer}));
  const clothes=all.filter(c=>c.layer!=='footwear')
    .sort((a,b)=>priority.indexOf(a.layer)-priority.indexOf(b.layer));
  const shoes=all.filter(c=>c.layer==='footwear');
  const slots=Array(items.length);
  const rows=Math.ceil(clothes.length/2);
  clothes.forEach(({index},i)=>{
    const row=Math.floor(i/2), t=rows>1?row/(rows-1):0;
    const single=i===clothes.length-1&&i%2===0;
    slots[index]={
      x:(single?33:i%2?54:16)-9*t,
      y:(rows===1?30:25)+21*t+(i%2)*3,
      w:single?52:43, h:47,z:row+1
    };
  });
  shoes.forEach(({index},i)=>{
    slots[index]={x:54+42*i/shoes.length,y:74,w:42/shoes.length,h:22,z:10};
  });
  return slots;
}
