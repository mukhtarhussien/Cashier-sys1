const input = document.querySelector('#barcode');
const body = document.querySelector('#items');
const message = document.querySelector('#message');
const suggestions = document.querySelector('#suggestions');
const cart = new Map();
let busy = false;
let searchTimer;
const money = n => new Intl.NumberFormat('ar-IQ').format(n);
function draw() {
  if (!cart.size) body.innerHTML = '<tr><td colspan="4" class="empty">ابحث عن مادة أو امسح أول باركود</td></tr>';
  else body.innerHTML = [...cart.entries()].map(([key,p]) => '<tr><td>'+p.name+'</td><td>'+money(p.price)+' د.ع</td><td><button class="step" onclick="qty(\''+key+'\',-1)" aria-label="تقليل">−</button> '+p.quantity+' <button class="step" onclick="qty(\''+key+'\',1)" aria-label="زيادة">＋</button></td><td><button class="remove" onclick="removeItem(\''+key+'\')">حذف</button></td></tr>').join('');
  document.querySelector('#total').textContent = money([...cart.values()].reduce((sum,p)=>sum+p.price*p.quantity,0));
}
function addProduct(p) {
  const key=String(p.id);
  const old=cart.get(key); if(old) old.quantity++; else cart.set(key,{...p,cartKey:key,quantity:1});
  message.textContent='انضافت '+p.name; message.className='success'; suggestions.hidden=true; draw();
}
window.addManualItem = () => {
  const name=document.querySelector('#manual-name').value.trim();
  const price=Number(document.querySelector('#manual-price').value);
  const quantity=Number(document.querySelector('#manual-quantity').value);
  if(!name || !Number.isInteger(price) || price<0 || !Number.isInteger(quantity) || quantity<1) {
    message.textContent='اكتب اسم المادة وسعرها وكمية صحيحة';message.className='error';return;
  }
  const cartKey='manual-'+Date.now();
  cart.set(cartKey,{id:null,cartKey,name,price,quantity});
  message.textContent='انضافت للفاتورة، وتنحفظ ضمن المواد عند إتمام البيع';message.className='success';
  suggestions.hidden=true;input.value='';draw();input.focus();
};
function showManual(q) {
  const safe=q.replaceAll('&','&amp;').replaceAll('"','&quot;').replaceAll('<','&lt;');
  suggestions.innerHTML='<div class="manual-add"><b>المادة مو مسجلة</b><p>اكتب سعرها وكميتها، وتنضاف للمواد تلقائياً بعد إتمام البيع.</p><label>اسم المادة<input id="manual-name" value="'+safe+'"></label><label>السعر بالدينار<input id="manual-price" type="number" min="0" step="1" inputmode="numeric"></label><label>الكمية<input id="manual-quantity" type="number" min="1" step="1" value="1" inputmode="numeric"></label><button class="button primary" type="button" onclick="addManualItem()">إضافة للفاتورة</button></div>';
  suggestions.hidden=false;
}
async function byBarcode(code) {
  const res=await fetch('/api/product/'+encodeURIComponent(code)); const p=await res.json();
  if(!res.ok) throw new Error(p.error);
  addProduct(p);
}
window.qty = (key, diff) => { const p=cart.get(String(key)); if(!p)return; p.quantity+=diff; if(p.quantity<1) cart.delete(String(key)); draw(); };
window.removeItem = key => { cart.delete(String(key)); draw(); };
input.addEventListener('input', () => {
  clearTimeout(searchTimer); const q=input.value.trim();
  if(q.length<2) { suggestions.hidden=true; return; }
  searchTimer=setTimeout(async()=>{
    try {
      const res=await fetch('/api/products/search?q='+encodeURIComponent(q)); const rows=await res.json();
      if(rows.length===1 && rows[0].barcode===q) { suggestions.hidden=true; return; }
      if(rows.length) suggestions.innerHTML=rows.map((p,i)=>'<button type="button" class="suggestion" data-i="'+i+'"><span>'+p.name+'</span><b>'+money(p.price)+' د.ع</b><small>'+(p.stock_tracked?'المخزون '+p.stock:'المخزون غير محسوب')+'</small></button>').join('');
      else { showManual(q); return; }
      suggestions.hidden=false;
      suggestions.querySelectorAll('button').forEach((button,i)=>button.addEventListener('click',()=>{addProduct(rows[i]);input.value='';suggestions.hidden=true;input.focus();}));
    } catch {}
  },220);
});
input.addEventListener('keydown', async e => {
  if (e.key !== 'Enter' || busy) return;
  e.preventDefault(); const code=input.value.trim(); if(!code) return;
  busy=true; clearTimeout(searchTimer); suggestions.hidden=true;
  try {
    const search=await fetch('/api/products/search?q='+encodeURIComponent(code)); const rows=await search.json();
    if(rows.length===1 && (rows[0].barcode===code || rows[0].name.toLocaleLowerCase()===code.toLocaleLowerCase())) addProduct(rows[0]);
    else if(rows.length) {
      suggestions.innerHTML=rows.map((p,i)=>'<button type="button" class="suggestion" data-i="'+i+'"><span>'+p.name+'</span><b>'+money(p.price)+' د.ع</b></button>').join('');
      suggestions.hidden=false;
      suggestions.querySelectorAll('button').forEach((button,i)=>button.onclick=()=>{addProduct(rows[i]);input.value='';});
      return;
    } else { showManual(code); return; }
    input.value='';
  } catch(err) { message.textContent=err.message; message.className='error'; }
  finally { busy=false; input.focus(); }
});
window.checkout = async type => {
  if(!cart.size) { message.textContent='أضف مادة أولاً'; message.className='error'; input.focus(); return; }
  let customer=''; if(type==='debt') { customer=prompt('اكتب اسم الزبون للدين:'); if(!customer || !customer.trim()) return; }
  const res=await fetch('/checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({payment_type:type,customer,items:[...cart.values()].map(p=>({id:p.id,name:p.name,price:p.price,quantity:p.quantity}))})});
  const data=await res.json(); if(!res.ok) { message.textContent=data.error; message.className='error'; return; }
  window.location.href='/?saved='+data.invoice_id;
};

const cameraButton=document.querySelector('#camera-button');
const dialog=document.querySelector('#camera-dialog');
const cameraMessage=document.querySelector('#camera-message');
let cameraReader=null;
async function startCamera() {
  dialog.showModal(); cameraMessage.textContent='بانتظار إذن الكاميرا…';
  try {
    if(!window.Html5Qrcode) throw new Error('ماسح الكاميرا مو متوفر');
    cameraReader=new Html5Qrcode('camera-scanner',{formatsToSupport:[Html5QrcodeSupportedFormats.QR_CODE,Html5QrcodeSupportedFormats.EAN_13,Html5QrcodeSupportedFormats.EAN_8,Html5QrcodeSupportedFormats.UPC_A,Html5QrcodeSupportedFormats.UPC_E,Html5QrcodeSupportedFormats.CODE_128,Html5QrcodeSupportedFormats.CODE_39,Html5QrcodeSupportedFormats.ITF]});
    await cameraReader.start({facingMode:'environment'},{fps:10,qrbox:{width:260,height:180}},async value=>{
      await stopCamera(); dialog.close(); input.value='';
      try { await byBarcode(value); }
      catch(err) { message.textContent=err.message; message.className='error'; }
      input.focus();
    },()=>{});
    cameraMessage.textContent='وجّه الكاميرا نحو الباركود أو QR.';
  } catch(err) { await stopCamera(); cameraMessage.textContent=String(err).toLowerCase().includes('notallowed')?'إذن الكاميرا مرفوض. اسمح للمتصفح باستخدام الكاميرا من إعدادات الموقع.':'تعذر تشغيل الكاميرا. تأكد من توصيلها وجرّب مرة ثانية.'; }
}
async function stopCamera(){if(cameraReader){try{await cameraReader.stop();cameraReader.clear();}catch{}cameraReader=null;}}
cameraButton.addEventListener('click',startCamera);
document.querySelector('#close-camera').addEventListener('click',async()=>{await stopCamera();dialog.close();input.focus();});
dialog.addEventListener('close',()=>{stopCamera();});
