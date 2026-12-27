// Fit independent clothing images inside the actual suitcase's inner floor.
// Coordinates are percentages of the raster. No box crosses another box.
const priority={outer:0,mid:1,inner:2,bottom:3,accessory:4};
export function packingLayout(items){
  const output=Array(items.length);
  const indexed=items.map((item,index)=>({item,index}));
  const shoes=indexed.filter(x=>x.item.layer==='footwear');
  const folded=indexed.filter(x=>x.item.layer!=='footwear').sort((a,b)=>(priority[a.item.layer]??5)-(priority[b.item.layer]??5));
  const end=shoes.length?69:87;
  const rows=Math.max(1,Math.ceil(folded.length/2));
  const gap=1.6;
  const h=(46-(rows-1)*gap)/rows;
  for(let row=0;row<rows;row++){
    const group=folded.slice(row*2,row*2+2);
    // Perspective: the lower row can use more of the left edge.
    const left=rows===1?22:22-(9*row/(rows-1));
    const available=end-left;
    const w=(available-(group.length-1)*gap)/Math.max(1,group.length);
    group.forEach(({index},i)=>{output[index]={x:left+i*(w+gap),y:24+row*(h+gap),w,h}});
  }
  const sh=(42-(shoes.length-1)*gap)/Math.max(1,shoes.length);
  shoes.forEach(({index},i)=>{output[index]={x:71,y:27+i*(sh+gap),w:16,h:sh}});
  return output;
}
