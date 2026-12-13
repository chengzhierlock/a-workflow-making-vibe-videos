// Renderer for review and export. Each shot is an independent encoded cache entry.
const {chromium}=require('playwright')
const fs=require('node:fs'), path=require('node:path')
const {pathToFileURL}=require('node:url')
const {spawn}=require('node:child_process')
const {once}=require('node:events')
const plan=JSON.parse(fs.readFileSync(process.argv[2],'utf8'))
const options={headless:true}
const local=process.env.CHROME_BIN||'C:/Program Files/Google/Chrome/Application/chrome.exe'
if(fs.existsSync(local))options.executablePath=local
const jobs=plan.jobs
async function stage(browser,width){
  const page=await browser.newPage({viewport:{width,height:width*16/9}})
  await page.goto(pathToFileURL(path.join(__dirname,'stage.html')).href)
  const cdp=await page.context().newCDPSession(page)
  return {
    load:job=>page.evaluate(data=>window.loadShot(data),{shot:job.shot,account:plan.account}),
    draw:async(ms,overlay=false,cover='')=>{
      const issues=await page.evaluate(([m,u,c])=>window.draw(m,u,c),[ms,overlay,cover])
      if(issues.length)throw Error(issues.join(' / '))
    },
    async jpeg(){
      const frame=await cdp.send('Page.captureScreenshot',{format:'jpeg',quality:94})
      return Buffer.from(frame.data,'base64')
    },
    close:()=>page.close()
  }
}
async function review(browser){
  const s=await stage(browser,1080)
  const save=async name=>fs.writeFileSync(path.join(plan.dir,name+'.jpg'),await s.jpeg())
  for(const [i,job] of jobs.entries()){
    await s.load(job)
    for(const cue of job.shot.cues)await s.draw((cue.start+cue.end)/2)
    if(!i){await s.draw(0);await save('first')}
    if(i===jobs.length-1){await s.draw(job.shot.duration-1);await save('last')}
    await s.draw(job.shot.duration*.58,true)
    await save('phone-'+(i+1))
    if(i<2){
      await s.draw(job.shot.duration*.68,false,plan.covers[i])
      await save('cover-'+(i+1))
    }
    if(i===0&&jobs.length===1){
      await s.draw(job.shot.duration*.74,false,plan.covers[1]);await save('cover-2')
    }
  }
  await s.close()
}
async function encode(s,job){
  await s.load(job)
  const temp=job.path+'.'+process.pid+'.mp4'
  const child=spawn(plan.ffmpeg,['-hide_banner','-loglevel','error','-y','-f','image2pipe','-framerate',
    String(plan.fps),'-c:v','mjpeg','-i','pipe:0','-an','-c:v','libx264','-threads','3','-bf','0',
    '-pix_fmt','yuv420p','-crf',plan.width===1080?'17':'23','-preset','veryfast',
    '-video_track_timescale','90000',temp],{windowsHide:true,stdio:['pipe','ignore','inherit']})
  const exit=once(child,'close')
  let fault
  child.stdin.on('error',e=>{fault=e})
  try{
    for(let i=0;i<job.frames;i++){
      if(fault)throw fault
      await s.draw(i*1000/plan.fps)
      if(!child.stdin.write(await s.jpeg()))await once(child.stdin,'drain')
    }
    child.stdin.end()
    if((await exit)[0]!==0||fault)throw fault||Error('编码失败')
    fs.renameSync(temp,job.path)
    console.log('encoded',job.index,job.frames)
  }finally{if(child.exitCode===null)child.kill()}
}
async function run(){
  const browser=await chromium.launch(options)
  try{
    await review(browser)
    if(plan.check)return
    const pending=[...new Map(jobs.filter(j=>!j.cached).map(j=>[j.path,j])).values()]
    await Promise.all(Array.from({length:Math.min(pending.length,plan.workers)},async()=>{
      const s=await stage(browser,plan.width)
      while(pending.length)await encode(s,pending.shift())
      await s.close()
    }))
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
