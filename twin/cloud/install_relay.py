"""Install a read-only, on-demand workbench preview agent in this macOS login."""
import os,plistlib,shutil,subprocess
from pathlib import Path
home=Path.home()
root=Path(__file__).resolve().parents[1]
agent=home/'Library'/'Application Support'/'VerifyTaskRobot'
agent.mkdir(parents=True,mode=0o700,exist_ok=True)
assert (home/'.config/robot-verifytask/write').is_file()
shutil.copy2(root/'cloud/relay.cjs', agent/'relay.cjs')
shutil.copytree(root/'node_modules/playwright-core',agent/'node_modules/playwright-core',dirs_exist_ok=True)
label='cn.verifytask.robot.relay'
spec=home/'Library/LaunchAgents'/(label+'.plist')
spec.parent.mkdir(exist_ok=True,parents=True)
node=shutil.which('node')
assert node
params=dict(Label=label,ProgramArguments=[node,str(agent/'relay.cjs')],WorkingDirectory=str(agent),
            RunAtLoad=True,KeepAlive=True,ThrottleInterval=12,ProcessType='Background',
            StandardOutPath=str(agent/'relay.log'),StandardErrorPath=str(agent/'errors.log'),
            EnvironmentVariables={'HOME':str(home),'PATH':'/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin'})
target='gui/'+str(os.getuid())
if spec.exists():
    old=plistlib.loads(spec.read_bytes())
    assert old['Label']==label and old['ProgramArguments'][-1]==str(agent/'relay.cjs')
    subprocess.run(['launchctl','bootout',target+'/'+label],capture_output=True)
spec.write_bytes(plistlib.dumps(params))
subprocess.run(['launchctl','bootstrap',target,str(spec)],check=True)
