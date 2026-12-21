const presets = {
 price:{endpoint:"/api/cart/update",body:{product_id:101,quantity:1,unit_price:"1.00",price_unit:"dollars"},lesson:"Change unit_price and compare the returned total. Enter 1.00 with Dollars, or 100 with Cents. Secure mode must ignore the supplied price and use the catalog price. Also test quantity -1."},
 coupon:{endpoint:"/api/checkout",body:{product_id:303,quantity:1,coupon:"WELCOME20"},lesson:"Create an order with WELCOME20, then repeat as the same account. Secure mode should reject a second redemption. Reset data between independent runs."},
 workflow:{endpoint:"/api/order/confirm",body:{order_id:"PASTE_ORDER_ID_HERE"},lesson:"First create an order through /api/checkout, copy its order_id into this body, and confirm without simulating payment. Secure mode should reject unpaid orders."},
 race:{endpoint:"/api/voucher/redeem",body:{voucher:"GIFT-500",order_id:"race-one",amount:"500.00",amount_unit:"dollars"},lesson:"Reset first. Send two simultaneous requests with distinct order IDs. You can enter 500.00 Dollars or 50000 Cents. Vulnerable mode has an intentional check-then-act delay; secure mode serializes and atomically debits."},
 limit:{endpoint:"/api/checkout",body:{product_id:202,quantity:2},lesson:"Try quantity 2, then two separate quantity-1 orders. Secure mode enforces the cumulative per-customer limit."}
};
function loadPreset(){
 const p=presets[document.getElementById('exercise').value];
 document.getElementById('endpoint').value=p.endpoint;
 document.getElementById('body').value=JSON.stringify(p.body,null,2);
 document.getElementById('lesson').textContent=p.lesson;
 const unitControl=document.getElementById('money-unit');
 if(unitControl){
   const key=p.endpoint==='/api/cart/update'?'price_unit':(p.endpoint==='/api/voucher/redeem'?'amount_unit':null);
   unitControl.value=key?(p.body[key]||'dollars'):'dollars';
   unitControl.disabled=!key;
 }
}
function applyMoneyUnit(){
 const exercise=document.getElementById('exercise').value;
 const unit=document.getElementById('money-unit').value;
 const key=exercise==='price'?'price_unit':(exercise==='race'?'amount_unit':null);
 if(!key)return;
 try{
   const body=JSON.parse(document.getElementById('body').value);
   body[key]=unit;
   document.getElementById('body').value=JSON.stringify(body,null,2);
 }catch(e){}
}
function preset(k){document.getElementById('exercise').value=k;loadPreset();}
async function sendRequest(){
 const body=JSON.parse(document.getElementById('body').value);
 const exercise=document.getElementById('exercise').value;
 if(exercise==='price')body.price_unit=document.getElementById('money-unit').value;
 if(exercise==='race')body.amount_unit=document.getElementById('money-unit').value;
 await request(document.getElementById('endpoint').value,body);
}
async function request(path,body){const out=document.getElementById('output'),st=document.getElementById('status');st.textContent='Sending…';try{const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const data=await r.json();st.textContent=`HTTP ${r.status}`;out.textContent=JSON.stringify(data,null,2);}catch(e){st.textContent='Request failed';out.textContent=String(e);}}
async function runRace(){if(document.getElementById('exercise').value!=='race'){document.getElementById('status').textContent='Select the race exercise first';return;}const base=JSON.parse(document.getElementById('body').value);base.amount_unit=document.getElementById('money-unit').value;const a={...base,order_id:'parallel-A'},b={...base,order_id:'parallel-B'};const out=document.getElementById('output');document.getElementById('status').textContent='Sending concurrently…';const results=await Promise.all([fetch('/api/voucher/redeem',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(a)}),fetch('/api/voucher/redeem',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})]);const payload=[];for(let i=0;i<results.length;i++)payload.push({request:i?'parallel-B':'parallel-A',http_status:results[i].status,response:await results[i].json()});document.getElementById('status').textContent='Two responses received';out.textContent=JSON.stringify(payload,null,2);}
async function resetLab(){const r=await fetch('/api/reset',{method:'POST'});const d=await r.json();document.getElementById('status').textContent='Reset complete';document.getElementById('output').textContent=JSON.stringify(d,null,2);}
loadPreset();
