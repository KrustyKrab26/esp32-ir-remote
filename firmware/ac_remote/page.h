// page.h - Trang web dieu khien may lanh (tach rieng de bo tien xu ly Arduino
// khong doc nham cac dong JavaScript "function ..." thanh ham C++).
#pragma once

const char kPage[] = R"HTML(<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Máy lạnh</title>
<style>
body{font-family:sans-serif;max-width:440px;margin:0 auto;padding:10px 14px;background:#f2f4f7;color:#222}
h2{margin:6px 0 4px;text-align:center}
.card{background:#fff;border-radius:14px;padding:14px;margin:10px 0;box-shadow:0 1px 3px rgba(0,0,0,.12)}
#env{display:flex;justify-content:space-around;text-align:center}
.v{font-size:28px;font-weight:bold}
.lbl{font-size:13px;color:#666;margin-top:6px}
#pw{text-align:center;font-weight:bold;font-size:18px}
.on{color:#1a8f3c}.off{color:#b33}
.temp{display:flex;align-items:center;justify-content:center;gap:16px;margin:4px 0 8px}
.temp b{font-size:56px;min-width:110px;text-align:center}
.big{width:64px;height:64px;border-radius:50%;font-size:34px;border:1px solid #bbb;background:#eef3fb}
.row{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0}
.row button{flex:1 1 28%;padding:12px 4px;font-size:15px;border-radius:10px;border:1px solid #c5c9d0;background:#f7f8fa}
.row button.sel{background:#185FA5;color:#fff;border-color:#185FA5}
.pwr{display:flex;gap:10px;margin-top:12px}
.pwr button{flex:1;padding:16px;font-size:20px;font-weight:bold;border-radius:12px;border:0;color:#fff}
#bOn{background:#1a8f3c}#bOff{background:#b33}
#st{text-align:center;min-height:1.4em;font-size:15px;color:#333}
</style></head><body>
<h2>Máy lạnh</h2>
<div class="card" id="env">
<div><div class="v" id="t">--</div><div class="lbl">°C trong phòng</div></div>
<div><div class="v" id="h">--</div><div class="lbl">% độ ẩm</div></div>
</div>
<div class="card">
<div id="pw">Đang tải...</div>
<div class="temp"><button class="big" onclick="tt(-1)">−</button><b><span id="tv">--</span>°</b><button class="big" onclick="tt(1)">+</button></div>
<div class="lbl">Chế độ</div><div class="row" id="modes"></div>
<div class="lbl">Quạt</div><div class="row" id="fans"></div>
<div class="row"><button id="sw" onclick="sw()">Đảo gió</button></div>
<div class="pwr"><button id="bOn" onclick="send('on')">BẬT</button><button id="bOff" onclick="send('off')">TẮT</button></div>
<div class="row"><button onclick="hg(30)">Tắt sau 30 phút</button><button onclick="hg(60)">1 tiếng</button><button onclick="hg(120)">2 tiếng</button><button onclick="hg(240)">4 tiếng</button></div>
<div class="row"><button id="hgst" onclick="hgx()" hidden></button></div>
</div>
<div id="st"></div>
<p class="lbl" id="envst" style="text-align:center"></p>
<p class="lbl" style="text-align:center"><a href="/wifi">Cài WiFi nhà</a></p>
<script>
var M=[['cool','Làm lạnh'],['heat','Sưởi'],['dry','Hút ẩm'],['fan','Quạt'],['auto','Tự động']];
var F=[['auto','Tự động'],['low','Thấp'],['normal','Vừa'],['high','Cao']];
var S=null,busy=false,again=false,pact='',gen=0;
function $(i){return document.getElementById(i)}
function st(x){$('st').textContent=x}
function mk(id,arr,fn){var h='';arr.forEach(function(a){h+='<button data-k="'+a[0]+'" onclick="'+fn+'(\''+a[0]+'\')">'+a[1]+'</button>'});$(id).innerHTML=h}
mk('modes',M,'mm');mk('fans',F,'ff');
function draw(){if(!S)return;$('tv').textContent=S.temp;
$('pw').textContent=S.power?'Máy đang BẬT':'Máy đang TẮT';$('pw').className=S.power?'on':'off';
[['modes',S.mode],['fans',S.fan]].forEach(function(p){var bs=$(p[0]).children;for(var i=0;i<bs.length;i++)bs[i].className=(bs[i].dataset.k==p[1])?'sel':''});
$('sw').className=S.swing?'sel':'';$('sw').textContent=S.swing?'Đảo gió: BẬT':'Đảo gió: tắt'}
// Bam la gui ngay. Neu lenh truoc chua xong thi gop lai, xong se gui trang thai moi nhat.
function send(act){if(!S)return;gen++;if(act)pact=act;if(busy){again=true;return}go()}
function go(){var a=pact,t0=Date.now();pact='';again=false;busy=true;st('Đang gửi...');
fetch('/ac?mode='+S.mode+'&temp='+S.temp+'&fan='+S.fan+'&swing='+(S.swing?1:0)+(a?'&act='+a:''))
.then(function(r){return r.json()}).then(function(d){busy=false;if(again){go();return}
if(d.state){S=d.state;draw()}st(d.msg+' ('+(Date.now()-t0)+' ms)')})
.catch(function(){busy=false;st('Lỗi kết nối với ESP32');if(again)go()})}
function now(){draw();send('')}
function tt(d){if(!S)return;S.temp=Math.min(30,Math.max(16,S.temp+d));now()}
function mm(k){if(!S)return;S.mode=k;now()}
function ff(k){if(!S)return;S.fan=k;now()}
function sw(){if(!S)return;S.swing=!S.swing;now()}
function hg(m){var b=new URLSearchParams();b.append('id','web');b.append('in',m*60);b.append('act','off');
hgd().then(function(){return fetch('/timer',{method:'POST',body:b})}).then(function(){st('Đã hẹn giờ tắt');hgs()}).catch(function(){st('Lỗi hẹn giờ')})}
function hgd(){var t=$('hgst').dataset.ids;return Promise.all((t?t.split(','):[]).map(function(i){return fetch('/timer/del?id='+i)}))}
function hgx(){hgd().then(hgs)}
function hgs(){fetch('/timers').then(function(r){return r.json()}).then(function(d){var t=d.timers.filter(function(x){return x.act=='off'}),b=$('hgst');
b.hidden=!t.length;b.dataset.ids=t.map(function(x){return x.id}).join(',');if(t.length){var m=Math.ceil(Math.min.apply(null,t.map(function(x){return x.left}))/60);
b.textContent='Tắt sau '+(m>=60?Math.floor(m/60)+' tiếng ':'')+(m%60)+' phút - bấm để hủy'}}).catch(function(){})}
hgs();setInterval(hgs,20000);
function sync(){if(busy)return;var g=gen;fetch('/state').then(function(r){return r.json()}).then(function(d){if(!busy&&g==gen){S=d;draw()}}).catch(function(){})}
function env(){fetch('/sensor').then(function(r){return r.json()}).then(function(d){
if(d.ok){$('t').textContent=d.t.toFixed(0);$('h').textContent=d.h.toFixed(0);$('envst').textContent=d.age>30?'Số đo DHT11 đã cũ, kiểm tra dây':''}
else{$('envst').textContent='Chưa đọc được DHT11'}}).catch(function(){})}
sync();env();setInterval(env,5000);setInterval(sync,4000);
</script></body></html>)HTML";

// Trang cai WiFi nha: http://192.168.4.1/wifi
const char kWifiPage[] = R"HTML(<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Cài WiFi nhà</title>
<style>
body{font-family:sans-serif;max-width:440px;margin:0 auto;padding:10px 14px;background:#f2f4f7;color:#222}
.card{background:#fff;border-radius:14px;padding:14px;margin:10px 0;box-shadow:0 1px 3px rgba(0,0,0,.12)}
input,select,button{width:100%;box-sizing:border-box;padding:12px;font-size:16px;margin:6px 0;border-radius:10px;border:1px solid #c5c9d0}
button{background:#185FA5;color:#fff;border:0;font-weight:bold}
.lbl{font-size:13px;color:#666}#info{white-space:pre-line}
</style></head><body>
<h2 style="text-align:center">Cài WiFi nhà</h2>
<div class="card"><div class="lbl">Trạng thái</div><div id="info">Đang tải...</div></div>
<div class="card">
<button type="button" onclick="scan()" id="bs" style="background:#eef3fb;color:#185FA5">Quét WiFi xung quanh</button>
<select id="list" onchange="if(this.value)document.getElementById('ssid').value=this.value"><option value="">(chưa quét)</option></select>
<input id="ssid" placeholder="Tên WiFi (SSID)" autocomplete="off">
<input id="pass" type="password" placeholder="Mật khẩu WiFi" autocomplete="off">
<button onclick="save()">Lưu và kết nối</button>
<div class="lbl">ESP32 chỉ dùng WiFi 2.4 GHz. WiFi "IR-Remote" vẫn luôn bật để cài lại khi cần.</div>
</div>
<p style="text-align:center"><a href="/">← Về trang điều khiển</a></p>
<script>
function $(i){return document.getElementById(i)}
function info(){fetch('/info').then(function(r){return r.json()}).then(function(d){var s=d.sta,t;
if(!s.ssid)t='Chưa cài WiFi nhà';
else if(s.state=='connected')t='Đã vào "'+s.ssid+'"\nĐịa chỉ: http://'+s.ip+'\nhoặc http://'+d.hostname+'\nSóng: '+s.rssi+' dBm';
else if(s.state=='connecting')t='Đang kết nối "'+s.ssid+'"...';
else t='Không vào được "'+s.ssid+'" (sai mật khẩu hoặc xa quá). Tự thử lại sau 2 phút.';
$('info').textContent=t}).catch(function(){})}
function scan(){$('bs').textContent='Đang quét...';fetch('/scan').then(function(r){return r.json()}).then(function(a){
var seen={},h='<option value="">-- chọn WiFi --</option>';a.sort(function(x,y){return y.rssi-x.rssi});
a.forEach(function(n){if(!n.ssid||seen[n.ssid])return;seen[n.ssid]=1;var o=document.createElement('option');o.value=n.ssid;o.textContent=n.ssid+' ('+n.rssi+' dBm)';h+=o.outerHTML});
$('list').innerHTML=h;$('bs').textContent='Quét lại'}).catch(function(){$('bs').textContent='Quét lỗi, thử lại'})}
function save(){var b=new URLSearchParams();b.append('ssid',$('ssid').value);b.append('pass',$('pass').value);
fetch('/wifi',{method:'POST',body:b}).then(function(r){return r.json()}).then(function(d){$('info').textContent=d.msg;$('pass').value=''})
.catch(function(){$('info').textContent='Lỗi gửi'})}
info();setInterval(info,3000);
</script></body></html>)HTML";
