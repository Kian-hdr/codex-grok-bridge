// A write capability belongs to one submission. Only the Mac knows its read capability.
// No redirects, executable commands, outbound requests, credential forwarding or public results.
const noCache = {"Cache-Control":"no-store", "Content-Type":"application/json"};
const status = (code, obj=null) => new Response(obj===null?null:JSON.stringify(obj),{status:code,headers:noCache});
const enc = new TextEncoder();
const allowed = ["protocol","job_id","nonce","status","answer"].sort().join();
export default {
  async fetch(req,env) {
    const url = new URL(req.url);
    const match = /^\/v1\/([0-9a-f]{32})\/(\d{10})$/.exec(url.pathname);
    if (!match || url.protocol!=="https:" || url.search || !env.OWNER || !["POST","GET","DELETE"].includes(req.method)) return status(404);
    const [,job,expires]=match;
    const now=Math.floor(Date.now()/1000);
    if (+expires<=now || +expires>now+86460) return status(410);
    const auth=req.headers.get("Authorization");
    if (!/^Bearer [0-9a-f]{64}$/.test(auth||"")) return status(401);
    const key=await crypto.subtle.importKey("raw",enc.encode(env.OWNER),{name:"HMAC",hash:"SHA-256"},false,["verify"]);
    const bytes=Uint8Array.from(auth.slice(7).match(/../g),p=>parseInt(p,16));
    const op=req.method==="POST"?"put":"read";
    if (!await crypto.subtle.verify("HMAC",key,bytes,enc.encode([op,job,expires].join("/"))))return status(403);
    if (op==="put") {
      const size=Number(req.headers.get("content-length"));
      if (!Number.isInteger(size)||size<=0||size>65536||!/^application\/json(?:;|$)/i.test(req.headers.get("content-type")||""))return status(400);
      let body;
      try{body=await req.json()}catch{return status(400)}
      if(!body || Object.keys(body).sort().join()!==allowed || body.job_id!==job ||
         typeof body.nonce!=="string"||!/^[a-f0-9]{32}$/.test(body.nonce) ||
         typeof body.protocol!=="string"||!/^[a-z0-9-]{1,80}$/.test(body.protocol)||
         !["completed","blocked","failed"].includes(body.status)||typeof body.answer!=="string"||
         !body.answer.trim()||enc.encode(JSON.stringify(body)).length>65536)return status(400);
      return env.MAILBOX.getByName(job).storeReply(body,+expires);
    }
    const box=env.MAILBOX.getByName(job);
    if(req.method==="DELETE")return box.ack();
    return req.headers.get("Accept")==="text/event-stream" ? box.subscribe(+expires) : box.retrieve();
  }
};
import {DurableObject} from "cloudflare:workers";
export class Reply extends DurableObject {
  subscribers = new Map();
  stopLink(ctl){
    const channel=this.subscribers.get(ctl);
    if(channel!==undefined)clearInterval(channel);
    this.subscribers.delete(ctl);
  }
  notify(){
    for (const ctl of this.subscribers.keys()){
      this.stopLink(ctl);
      try{ctl.enqueue(enc.encode("event: ready\ndata: 1\n\n"));ctl.close()}catch{}
    }
    this.subscribers.clear();
  }
  async subscribe(expires) {
    return this.ctx.blockConcurrencyWhile(async()=>{
      if(await this.ctx.storage.get("finished"))return status(410);
      if(this.subscribers.size>=5)return status(429);
      const ready=!!await this.ctx.storage.get("data");
      if(!ready)await this.ctx.storage.setAlarm(expires*1000);
      let ctl;
      const body=new ReadableStream({
        start:controller=>{
          ctl=controller;
          if(ready){ctl.enqueue(enc.encode("event: ready\ndata: 1\n\n"));ctl.close()}
          else {ctl.enqueue(enc.encode(": connected\n\n"));
            // Transport-only comment while an authorized stream is open.
            // No reply fetch, model run, thread wakeup or idle timer without a client.
            const keepalive=setInterval(()=>{
              try {ctl.enqueue(enc.encode(": keepalive\n\n"))}
              catch {this.stopLink(ctl)}
            },15000);
            this.subscribers.set(ctl,keepalive);}
        },
        cancel:()=>this.stopLink(ctl)
      });
      return new Response(body,{headers:{"Cache-Control":"no-store","Content-Type":"text/event-stream"}});
    });
  }
  async storeReply(data,expires){
    return this.ctx.blockConcurrencyWhile(async()=>{
      if(await this.ctx.storage.get("finished"))return status(410);
      const old=await this.ctx.storage.get("data");
      if(old)return status(409);
      await this.ctx.storage.setAlarm(expires*1000);
      await this.ctx.storage.put("data",data);
      this.notify();
      return status(201);
    });
  }
  async retrieve(){
    const data=await this.ctx.storage.get("data");
    return data?status(200,data):status(204);
  }
  async ack(){
    return this.ctx.blockConcurrencyWhile(async()=>{
      if(!await this.ctx.storage.get("data"))return status(404);
      await this.ctx.storage.put("finished",true);
      await this.ctx.storage.delete("data");
      return status(204);
    });
  }
  async alarm(){this.notify();await this.ctx.storage.deleteAll()}
}
