async function csrfFetch(input, options={}) {
 const method=(options.method||"GET").toUpperCase();
 if(["POST","PUT","PATCH","DELETE"].includes(method)) {
  const token=document.querySelector('meta[name="csrf-token"]')?.content;
  const headers=new Headers(options.headers||{});
  if(token) headers.set("X-CSRF-Token",token);
  options={...options,headers};
 }
 return fetch(input,options);
}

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
async function request(path,body){const out=document.getElementById('output'),st=document.getElementById('status');st.textContent='Sending…';try{const r=await csrfFetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const data=await r.json();st.textContent=`HTTP ${r.status}`;out.textContent=JSON.stringify(data,null,2);}catch(e){st.textContent='Request failed';out.textContent=String(e);}}
async function runRace(){if(document.getElementById('exercise').value!=='race'){document.getElementById('status').textContent='Select the race exercise first';return;}const base=JSON.parse(document.getElementById('body').value);base.amount_unit=document.getElementById('money-unit').value;const a={...base,order_id:'parallel-A'},b={...base,order_id:'parallel-B'};const out=document.getElementById('output');document.getElementById('status').textContent='Sending concurrently…';const results=await Promise.all([csrfFetch('/api/voucher/redeem',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(a)}),csrfFetch('/api/voucher/redeem',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})]);const payload=[];for(let i=0;i<results.length;i++)payload.push({request:i?'parallel-B':'parallel-A',http_status:results[i].status,response:await results[i].json()});document.getElementById('status').textContent='Two responses received';out.textContent=JSON.stringify(payload,null,2);}
async function resetLab(){const r=await csrfFetch('/api/reset',{method:'POST'});const d=await r.json();document.getElementById('status').textContent='Reset complete';document.getElementById('output').textContent=JSON.stringify(d,null,2);}
loadPreset();


// Lightweight bilingual interface. Challenge payloads and API routes stay unchanged.
const shopLabTranslations = {
 en: {},
 fr: {
  'Business Logic Security Playground':'Laboratoire de sécurité métier',
  'LOCAL TRAINING ENVIRONMENT':'ENVIRONNEMENT DE FORMATION LOCAL',
  'Break the business logic.':'Comprends et teste la logique métier.',
  'Fix it like a defender.':'Corrige-la comme un défenseur.',
  'A safe, intentionally vulnerable e-commerce playground. Intercept requests with Burp Suite, test the rules, then switch to Secure Mode and compare.':'Un laboratoire e-commerce volontairement vulnérable. Intercepte les requêtes avec Burp Suite, teste les règles, puis passe en mode sécurisé pour comparer.',
  'Explore the labs':'Explorer les labs', 'Reset lab data':'Réinitialiser les données',
  'YOUR TEST IDENTITY':'TON IDENTITÉ DE TEST', 'Customer account · isolated database':'Compte client · base de données isolée',
  'Switch account':'Changer de compte', 'Both accounts use password:':'Les deux comptes utilisent le mot de passe :',
  '⚠ Lab safety':'⚠ Sécurité du laboratoire',
  'Local-only practice. No real money, payment gateway, shipping, or external services are connected.':'Exercice local uniquement. Aucun argent réel, paiement, livraison ou service externe.',
  'PRACTICE MODULES':'MODULES D’ENTRAÎNEMENT', 'Five attack surfaces':'Cinq surfaces d’attaque',
  'Use browser DevTools or Burp Repeater':'Utilise DevTools ou Burp Repeater',
  'Price & quantity tampering':'Modification du prix et de la quantité',
  'Can the client dictate the product price or submit an invalid quantity?':'Le client peut-il imposer un prix ou envoyer une quantité invalide ?',
  'Open test console →':'Ouvrir la console →', 'Coupon abuse':'Abus de coupons',
  'Can a single-use discount be redeemed repeatedly?':'Une réduction à usage unique peut-elle être réutilisée ?',
  'Workflow bypass':'Contournement du processus',
  'Can an unpaid order move directly to confirmed?':'Une commande non payée peut-elle être confirmée ?',
  'Race conditions':'Conditions de concurrence',
  'Can two simultaneous requests redeem one voucher twice?':'Deux requêtes simultanées peuvent-elles utiliser deux fois le même bon ?',
  'Purchase-limit bypass':'Contournement de la limite d’achat',
  'Can a customer exceed the maximum units across orders?':'Un client peut-il dépasser la limite d’achat sur plusieurs commandes ?',
  'INTERACTIVE REQUEST BUILDER':'CONSTRUCTEUR DE REQUÊTES', 'Send a lab request':'Envoyer une requête de test',
  'Same API endpoints used by Burp':'Mêmes points d’accès API que Burp',
  'Exercise':'Exercice', 'Endpoint':'Point d’accès', 'JSON body':'Corps JSON',
  'Send request':'Envoyer la requête', 'Send two in parallel':'Envoyer deux requêtes en parallèle',
  'Server response':'Réponse du serveur', 'Learning note':'Note pédagogique',
  'SEEDED CATALOG':'CATALOGUE DE TEST', 'Test products':'Produits de test',
  'Fictional prices · no checkout gateway':'Prix fictifs · aucun paiement réel',
  'LOCAL DATABASE':'BASE DE DONNÉES LOCALE', 'Recent test orders':'Commandes de test récentes',
  'Current account':'Compte actuel', 'No orders yet. Create one through the request builder.':'Aucune commande. Crée-en une avec le constructeur de requêtes.',
  'Researcher mindset:':'Réflexe de chercheur :',
  'a suspicious HTTP response is a lead, not proof. Verify the persisted state and business impact. Document baseline, modified request, server response, and final state.':'une réponse HTTP suspecte est une piste, pas une preuve. Vérifie les données enregistrées et l’impact métier. Documente la requête initiale, la requête modifiée, la réponse et l’état final.',
  'Local security training · No real transactions':'Formation locale en sécurité · Aucune transaction réelle',
  'More security challenges coming':'De nouveaux défis de sécurité arrivent',
  'Built on the existing ShopLab labs':'Construits à partir des labs ShopLab existants',
  'Guided challenges with hints, flags and explanations are planned for the next phase.':'Des défis guidés avec indices, flags et explications sont prévus pour la prochaine étape.',
  'Practice authorization checks and API trust boundaries in controlled exercises.':'Entraîne-toi à vérifier les autorisations et les limites de confiance des API.',
  'A challenge scoreboard and per-player progress will be added after the challenge engine.':'Un classement et le suivi des joueurs seront ajoutés après le moteur de défis.',
  'Your private lab environment':'Ton environnement de lab privé',
  'ONE PLAYER · ONE CONTAINER':'UN JOUEUR · UN CONTENEUR',
  'Start a private HTTP target for the active demo identity. Each player gets a separate container and an internal-only Docker network.':'Lance une cible HTTP privée pour le compte de démonstration actif. Chaque joueur reçoit son propre conteneur et un réseau Docker interne.',
  'HTTP Starter Target':'Cible HTTP de démarrage',
  'Beginner · 128 MB RAM · 0.5 CPU · no public port':'Débutant · 128 Mo RAM · 0,5 CPU · aucun port public',
  'Checking environment…':'Vérification de l’environnement…',
  'Launch lab':'Lancer le lab',
  'Stop lab':'Arrêter le lab', 'Open target':'Ouvrir la cible', 'Refresh status':'Actualiser le statut',
  'Starting your isolated container…':'Démarrage du conteneur isolé…',
  'Stopping your lab…':'Arrêt du lab…',
  'Opening your lab…':'Ouverture du lab…',
  'Demo account':'Compte de démonstration',
  'The container is isolated and starts without public access. A browser gateway / reverse proxy will be added in a later step before players can interact with its HTTP service.':'Le conteneur est isolé et sans accès public. Une passerelle / un reverse proxy sera ajouté avant de permettre aux joueurs d’utiliser son service HTTP.',
  'No active environment for this demo account.':'Aucun environnement actif pour ce compte de démonstration.'
 }
};
function applyLanguage(lang){
 const dict=shopLabTranslations[lang]||shopLabTranslations.en;
 document.documentElement.lang=lang;
 document.querySelectorAll('body *').forEach(el=>{
  if(el.children.length===0 && el.textContent.trim()){
   const original=el.dataset.enText || el.textContent.trim();
   if(!el.dataset.enText) el.dataset.enText=original;
   el.textContent=lang==='fr'?(dict[original]||original):original;
  }
 });
 const toggle=document.getElementById('language-toggle');
 if(toggle) toggle.textContent=lang==='fr'?'EN':'FR';
 try{localStorage.setItem('shoplab-language',lang)}catch(e){}
}
function toggleLanguage(){
 const current=document.documentElement.lang||'en';
 applyLanguage(current==='fr'?'en':'fr');
}
document.addEventListener('DOMContentLoaded',()=>{
 let saved='en'; try{saved=localStorage.getItem('shoplab-language')||'en'}catch(e){}
 applyLanguage(saved);
});


// CTF challenge browser and per-demo-user flag scoring.
async function loadCtfChallenges(){
 const host=document.getElementById('ctf-challenges'); if(!host)return;
 try{
  const response=await csrfFetch('/api/ctf/challenges'); const data=await response.json();
  document.getElementById('ctf-score').textContent=data.score;
  host.replaceChildren();
  data.challenges.forEach(ch=>{
   const card=document.createElement('article'); card.className='ctf-card';
   const tag=document.createElement('span'); tag.className='tag'; tag.textContent=ch.category+' · '+ch.difficulty;
   const title=document.createElement('h3'); title.textContent=ch.title;
   const desc=document.createElement('p'); desc.textContent=ch.description;
   const points=document.createElement('p'); points.className='ctf-points'; points.textContent=ch.points+' points';
   const hint=document.createElement('button'); hint.className='secondary'; hint.type='button'; hint.textContent='Show hint';
   const hintText=document.createElement('p'); hintText.className='ctf-hint'; hintText.hidden=true;
   hint.addEventListener('click',async()=>{const r=await csrfFetch('/api/ctf/hint/'+encodeURIComponent(ch.id));const d=await r.json();hintText.textContent=d.hint;hintText.hidden=false;});
   const input=document.createElement('input'); input.placeholder='SHOPLAB{your_flag}'; input.setAttribute('aria-label','Flag for '+ch.title); input.disabled=!!ch.solved;
   const submit=document.createElement('button'); submit.className='button'; submit.type='button'; submit.textContent=ch.solved?'Solved ✓':'Submit flag'; submit.disabled=!!ch.solved;
   submit.addEventListener('click',async()=>{
    const r=await csrfFetch('/api/ctf/submit',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({challenge_id:ch.id,flag:input.value})});
    const result=await r.json(); const feedback=document.getElementById('ctf-feedback');
    feedback.textContent=result.message||result.error||'Request complete';
    if(r.ok)loadCtfChallenges();
   });
   const controls=document.createElement('div'); controls.className='ctf-controls'; controls.append(input,submit);
   card.append(tag,title,desc,points,hint,hintText,controls); host.append(card);
  });
 }catch(e){host.textContent='Could not load challenges. Check the server and try again.';}
}
document.addEventListener('DOMContentLoaded',loadCtfChallenges);


// Per-demo-user isolated Docker environment controls.
// Never enable actions from a stale account or a request still in flight.
function setEnvironmentState(state, message){
 const status=document.getElementById('environment-status');
 if(status){
  status.dataset.enText=message;
  const dict=shopLabTranslations[document.documentElement.lang]||shopLabTranslations.en;
  status.textContent=dict[message]||message;
 }
 const enabled={
  'environment-start': state==='idle'||state==='stopped',
  'environment-open': state==='running',
  'environment-stop': state==='running'||state==='stopped',
  'environment-refresh': state!=='busy'
 };
 for(const [id,allowed] of Object.entries(enabled)){
  const control=document.getElementById(id);
  if(control)control.disabled=!allowed;
 }
}
async function refreshLabEnvironment(previousError=''){
 setEnvironmentState('busy','Checking environment…');
 const withError=message=>previousError?previousError+' · '+message:message;
 try{
  const response=await csrfFetch('/api/environments',{cache:'no-store'});
  const data=await response.json();
  if(!response.ok)throw new Error(data.error||'Manager unavailable');
  const env=(data.environments||[]).find(item=>item.challenge_id==='web-starter');
  if(env){
   const state=env.status==='running'?'running':'stopped';
   setEnvironmentState(state,withError('Status: '+env.status+' · Container '+env.container_id));
  }else{
   setEnvironmentState('idle',withError('No active environment for this demo account.'));
  }
 }catch(error){
  setEnvironmentState('unavailable',withError(error.message));
 }
}
async function startLabEnvironment(){
 setEnvironmentState('busy','Starting your isolated container…');
 try{
  const response=await csrfFetch('/api/environments/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({challenge_id:'web-starter'})});
  const data=await response.json();
  if(!response.ok)throw new Error(data.error||'Could not start the lab');
  await refreshLabEnvironment();
 }catch(error){await refreshLabEnvironment(error.message);}
}
async function openLabEnvironment(){
 setEnvironmentState('busy','Opening your lab…');
 try{
  const response=await csrfFetch('/api/environments/access',{method:'POST'});
  const data=await response.json();
  if(!response.ok)throw new Error(data.error||'Gateway access unavailable');
  window.location.assign(data.url);
 }catch(error){await refreshLabEnvironment(error.message);}
}
async function stopLabEnvironment(){
 setEnvironmentState('busy','Stopping your lab…');
 try{
  const response=await csrfFetch('/api/environments/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({challenge_id:'web-starter'})});
  const data=await response.json();
  if(!response.ok)throw new Error(data.error||'Could not stop the lab');
  await refreshLabEnvironment();
 }catch(error){await refreshLabEnvironment(error.message);}
}
document.addEventListener('DOMContentLoaded',()=>refreshLabEnvironment());
window.addEventListener('pageshow',event=>{
 if(event.persisted)window.location.reload();
});
