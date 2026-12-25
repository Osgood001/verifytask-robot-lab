"""Mac only. Read already decoded pixels on the user's Chrome workbench tab. No API calls."""
import json,base64,subprocess,time,os
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'observation'
def osa(code):
    return subprocess.check_output(['osascript','-'],input=('tell application "Google Chrome"\n'+code+'\nend tell').encode(),timeout=15).decode().strip()
tab=osa('''repeat with w in windows
  if URL of active tab of w is "http://127.0.0.1:8765/" then return id of active tab of w
end repeat
repeat with w in windows
  repeat with i from (count of tabs of w) to 1 by -1
   if URL of tab i of w is "http://127.0.0.1:8765/" then
    set active tab index of w to i
    return id of active tab of w
   end if
  end repeat
end repeat''')
assert tab.isdigit(),'No workbench tab'
js="""(()=>{const p=document.querySelector('#camera-frame'),q=document.querySelector('#camera-status');
if(document.hidden||p.hidden||!p.naturalWidth||!p.complete||!p.getClientRects().length)return '';
const c=document.createElement('canvas');c.width=p.naturalWidth;c.height=p.naturalHeight;
c.getContext('2d').drawImage(p,0,0);
return JSON.stringify({source:'Chrome workbench #camera-frame',at:new Date().toISOString(),time:q.innerText,fit:getComputedStyle(p).objectFit,
width:c.width,height:c.height,pixels:c.toDataURL('image/png').split(',')[1]})})()"""
meta=[];limit=time.time()+12
while len(meta)<7 and time.time()<limit:
    time.sleep(.35)
    v=osa('''repeat with w in windows
   if (id of active tab of w as string) is "'''+tab+'''" and URL of active tab of w is "http://127.0.0.1:8765/" then
     return execute active tab of w javascript '''+json.dumps(js.replace('\n',' '))+'''
   end if
end repeat''')
    if not v:continue
    data=json.loads(v);pix=base64.b64decode(data.pop('pixels'),validate=True)
    assert pix[:4]==b'\x89PNG' and len(pix)>10000
    if len(pix)<30000:continue
    (root/f'visible{len(meta)}.png').write_bytes(pix)
    meta.append(data)
if len(meta)<4:raise RuntimeError('No fresh visible workbench image')
(root/'visible.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False))
print(len(meta),meta[0],meta[-1])
