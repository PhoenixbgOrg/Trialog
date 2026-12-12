# SPDX-License-Identifier: AGPL-3.0-or-later
"""Истинският код за снимки от ui.html, изпълнен в Node срещу истински локален сървър.

Покрива бутон, Ctrl+V и влачене до записаната реплика. Node няма екран: видът на страницата
и самите събития на браузъра НЕ се доказват тук. Без Node тестът се пропуска."""
import base64
import http.server
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_image_upload as up  # noqa: E402

UI = (Path(__file__).resolve().parents[1] / "ui.html").read_text(encoding="utf-8")
NODE = shutil.which("node")
P1, P2 = up.PID, "20261212-120000-beef"

JS = r"""
const {code,base,token,p1,p2,png,png2}=JSON.parse(require('fs').readFileSync(0,'utf8'));
const assert=require('assert');
function el(){return{L:{},value:'',textContent:'',kids:[],classList:{add(){},remove(){}},
 addEventListener(n,f){this.L[n]=f},replaceChildren(...k){this.kids=k},click(){this.clicked=true}}}
const els={},$=s=>els[s]??=el(),sent=[];let gate=null,replyGate=null,replyWait=null;
const E=(tag,p,...k)=>Object.assign(el(),p,{tag,kids:k});
const net=async(u,o)=>{if(gate&&u.startsWith('/api/image'))await gate;return fetch(base+u,o)};
const post=async(u,d)=>{sent.push(d);const r=await net(u,{method:'POST',headers:{'Content-Type':'application/json','X-Trialog-Token':token},body:JSON.stringify(d)});if(replyGate){replyWait();await replyGate;}return r.ok?r.json():null};
const ui=new Function('$','E','TOKEN','tr','fetch','post','refresh',
 'let cur=null,seen=0;'+code+';return{open,names:()=>[...IMGS],idle:()=>imgQ}')($,E,token,x=>x,net,post,()=>{});
const file=(b,type='image/png',name='a.png')=>Object.assign(new Blob([Buffer.from(b,'base64')],{type}),{name});
const ev=o=>({preventDefault(){this.stopped=true},...o}),send=()=>$('#say').onsubmit(ev({}));
(async()=>{
 const add={
  button:f=>{$('#imgbtn').onclick();assert($('#imgfile').clicked);const t={files:[f],value:'x'};$('#imgfile').onchange({target:t});assert.equal(t.value,'')},
  paste:f=>{const e=ev({clipboardData:{files:[f]}});$('#msg').L.paste(e);assert(e.stopped)},
  drop:f=>{const o=ev({dataTransfer:{types:['Files'],files:[f]}});$('#say').L.dragover(o);assert(o.stopped);
   const e=ev({dataTransfer:{types:['Files'],files:[f]}});$('#say').L.drop(e);assert(e.stopped)}};
 for(const [way,go] of Object.entries(add)){ui.open(p1);go(file(png));await ui.idle();
  assert.equal(ui.names().length,1,way);assert.equal($('#imgs').kids.length,1,way);
  $('#msg').value=way;await send();assert.equal(ui.names().length,0,way);assert.equal($('#msg').value,'',way)}
 // махане с × и отказ по тип, размер и съдържание
 ui.open(p1);add.drop(file(png));await ui.idle();$('#imgs').kids[0].kids[1].onclick();assert.equal(ui.names().length,0);
 add.drop(file(png,'image/svg+xml','x.svg'));await ui.idle();assert.match($('#imgerr').textContent,/Само png/);
 add.drop({type:'image/png',size:5*1024*1024+1,name:'big.png'});await ui.idle();assert.match($('#imgerr').textContent,/над 5 MB/);
 add.drop(file(Buffer.from('<svg/>').toString('base64')));await ui.idle();assert.match($('#imgerr').textContent,/не е приета/);
 assert.equal(ui.names().length,0);
 // обикновен текст в клипборда не се спира
 const te=ev({clipboardData:{files:[]}});$('#msg').L.paste(te);assert(!te.stopped);
 // „Изпрати“ по време на качване (двоен клик): една реплика, със снимката
 let go;const hold=()=>{gate=new Promise(r=>{go=()=>{gate=null;r()}})};
 ui.open(p1);hold();add.drop(file(png2));$('#msg').value='бързо';let n=sent.length;
 const a=send(),b=send();go();await Promise.all([a,b]);
 assert.equal(sent.length,n+1);assert.equal(sent.at(-1).images.length,1);
 // смяна на проекта по време на качване: снимката не влиза в другия
 ui.open(p1);hold();add.drop(file(png));await new Promise(r=>setTimeout(r,20));ui.open(p2);go();await ui.idle();
 assert.equal(ui.names().length,0);
 // отговорът на изпращане в A не изчиства черновата в B
 ui.open(p1);$('#msg').value='еднакъв текст';let release;
 replyGate=new Promise(r=>{release=()=>{replyGate=null;r()}});
 const ready=new Promise(r=>{replyWait=r});const pending=send();await ready;
 ui.open(p2);$('#msg').value='еднакъв текст';add.drop(file(png));await ui.idle();
 const draftImages=ui.names();release();await pending;
 assert.equal($('#msg').value,'еднакъв текст');assert.deepEqual(ui.names(),draftImages);
 // неприета снимка спира изпращането, текстът остава
 ui.open(p2);add.drop(file(png,'image/svg+xml','x.svg'));$('#msg').value='текст';n=sent.length;await send();
 assert.equal(sent.length,n);assert.equal($('#msg').value,'текст');
})().catch(e=>{console.error(e);process.exit(1)});
"""


@unittest.skipUnless(NODE, "няма Node")
class ImageFlowTests(unittest.TestCase):
    setUp = up.ImageUploadTests.setUp

    def test_three_ways_end_in_saved_message(self):
        m = self.m
        for pid in (P1, P2):
            m.save({"id": pid, "title": "t", "task": "t", "agents": [], "status": "active", "reason": "", "round": 1,
                    "messages": [], "criteria": [], "decisions": [], "created": m.now()})
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), m.H)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        code = UI[UI.index("let IMGS=["):UI.index("function msgEl(")]
        b64 = lambda b: base64.b64encode(b).decode()
        data = {"code": code, "base": f"http://127.0.0.1:{port}", "token": m.TOKEN, "p1": P1, "p2": P2,
                "png": b64(up.make_png()), "png2": b64(up.make_png(False)[:-12] + up.png_chunk(b"teSt", b"2")
                                                       + up.png_chunk(b"IEND", b""))}
        with patch.object(m, "PORT", port), patch.object(m, "start_runner", lambda *a, **k: None):
            r = subprocess.run([NODE, "-e", JS], input=json.dumps(data), capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        msgs = [x for x in m.load(P1)["messages"] if x["who"] == "Собственик"]
        self.assertEqual([x["text"] for x in msgs], ["button", "paste", "drop", "бързо", "еднакъв текст"])
        for x in msgs[:-1]:
            self.assertEqual(len(x["images"]), 1)
            self.assertNotIn(b"GPS", Path(m.image_path(P1, x["images"][0])).read_bytes())
        self.assertEqual(m.load(P2)["messages"], [])


if __name__ == "__main__":
    unittest.main()
