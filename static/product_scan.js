const codeDialog=document.querySelector('#product-camera');
const codeMessage=document.querySelector('#product-camera-message');
const barcodeField=document.querySelector('#new-barcode');
let codeScanner=null;
async function stopCodeScanner(){
  if(!codeScanner)return;
  try{await codeScanner.stop();codeScanner.clear();}catch{}
  codeScanner=null;
}
document.querySelector('#scan-product-code').addEventListener('click',async()=>{
  codeDialog.showModal();
  if(!window.Html5Qrcode){codeMessage.textContent='ماسح الكاميرا غير متوفر.';return;}
  try{
    codeScanner=new Html5Qrcode('product-camera-reader',{formatsToSupport:[Html5QrcodeSupportedFormats.QR_CODE,Html5QrcodeSupportedFormats.EAN_13,Html5QrcodeSupportedFormats.EAN_8,Html5QrcodeSupportedFormats.UPC_A,Html5QrcodeSupportedFormats.UPC_E,Html5QrcodeSupportedFormats.CODE_128,Html5QrcodeSupportedFormats.CODE_39,Html5QrcodeSupportedFormats.ITF]});
    await codeScanner.start({facingMode:'environment'},{fps:10,qrbox:{width:260,height:180}},async value=>{
      barcodeField.value=value;
      await stopCodeScanner();codeDialog.close();barcodeField.focus();
    },()=>{});
    codeMessage.textContent='وجّه الكاميرا نحو الباركود أو QR.';
  }catch(error){await stopCodeScanner();codeMessage.textContent=String(error).toLowerCase().includes('notallowed')?'اسمح للمتصفح باستخدام الكاميرا من إعدادات الموقع.':'تعذر تشغيل الكاميرا. تأكد من وجود كاميرا وجرّب مرة ثانية.';}
});
document.querySelector('#close-product-camera').addEventListener('click',async()=>{await stopCodeScanner();codeDialog.close();});
codeDialog.addEventListener('close',()=>{stopCodeScanner();});
