"""Run with the SF3D interpreter. Uses a local temporary work folder, no live server."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient

TOOL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOL/'web'),str(TOOL)]
import finish_api
from tasks import Task

class Queue:
    def submit(self,task):
        self.last=task
        return task

class FinishTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        app=FastAPI()
        self.queue=Queue()
        def allowed(path):
            p=Path(path).resolve()
            self.assertIn(self.root,p.parents)
            return p
        finish_api.mount(app,self.queue,Task,allowed)
        self.api=TestClient(app)
        cfg=patch.object(finish_api.T,'load_config',return_value={'work_dir':str(self.root)})
        cfg.start()
        self.addCleanup(cfg.stop)

    def test_bad_parent(self):
        for value in ('../other','', '0'*32):
            response=self.api.post('/api/equip/finish',json={'op':'paint','id':value})
            self.assertEqual(response.status_code,400)

    def test_copy_and_uv_fallback(self):
        src=self.root/'item.glb'
        src.write_bytes(b'original')
        with patch.object(finish_api,'worker') as worker:
            def complete(t,folder,phase):
                self.assertEqual(phase,'improve')
                (folder/'result.glb').write_bytes(b'copy')
                (folder/'stats.json').write_text(json.dumps({'canTailor':False}),encoding='utf8')
            worker.side_effect=complete
            dests=[]
            for _ in range(2):
                response=self.api.post('/api/equip/finish',json={'path':str(src),'tailor':True})
                self.assertEqual(response.status_code,200)
                t=self.queue.last
                result=t.fn(t)
                self.assertEqual(result['warning'],'ineligible')
                dest=Path(result['folder'])
                self.assertEqual(dest.name,response.json()['token'])
                self.assertNotIn(dest,dests)
                dests.append(dest)
                with zipfile.ZipFile(dest/'armor.zip') as archive:
                    self.assertEqual(archive.read('result.glb'),b'copy')
                self.assertEqual(src.read_bytes(),b'original')

    # //#GPT: mask generation is scoped to the owning character and survives the ZIP handoff.
    def test_mask_pair(self):
        owner=self.root/"character"/"hero"
        (owner/"armor").mkdir(parents=True)
        src=owner/"armor"/"helmet.glb"
        src.write_bytes(b"old")
        src.with_suffix(".mask.json").write_bytes(b"[[0,0,1]]")
        (owner/"hero_landmarks_rigged.glb").write_bytes(b"body")
        out=self.root/"result"
        out.mkdir()
        (out/"result.glb").write_bytes(b"new")
        stats=dict(rigged=True)
        task=Task("equip","test",lambda _:None)
        def blender(t,folder,phase):
            self.assertEqual(phase,"mask")
            self.assertEqual((folder/"body.glb").read_bytes(),b"body")
            self.assertEqual((folder/"source.mask.json").read_bytes(),b"[[0,0,1]]")
            (folder/"body_mask.json").write_bytes(b"[[1,2,3]]")
            (folder/"mask_stats.json").write_bytes(b'{"added":1,"restored":1}')
        with patch.object(finish_api,"blender",side_effect=blender):
            finish_api.rebuild_mask(task,out,src,stats,Path)
        self.assertEqual(stats["bodyMask"],"maskReady")
        finish_api.result(out,stats,src)
        with zipfile.ZipFile(out/"armor.zip") as archive:
            self.assertEqual(archive.read("result.mask.json"),b"[[1,2,3]]")
        self.assertEqual(src.with_suffix(".mask.json").read_bytes(),b"[[0,0,1]]")

    def test_unbound_and_static(self):
        for rig in [False,True]:
            stats=dict(rigged=rig)
            with patch.object(finish_api,"blender") as blender:
                finish_api.rebuild_mask(None,self.root,self.root/"upload.glb",stats,Path)
                blender.assert_not_called()
            self.assertEqual(stats.get("bodyMask"),"maskUnbound" if rig else None)

    # //#GPT: failed or missing clips must not invalidate the mask. Only complete reports are packaged.
    def test_motion_status_and_report(self):
        src=self.root/"hero"/"armor"/"bracer.glb"
        src.parent.mkdir(parents=True)
        out=self.root/"output"
        out.mkdir()
        (out/"result.mask.json").write_bytes(b"[[0,0,1]]")
        stats=dict(bodyMask="maskReady")
        task=Task("equip","test",lambda _:None)
        def run():
            finish_api.check_motion(task,out,src,stats,Path)
            return stats["motionStatus"]
        self.assertEqual(run(),"motionMissing")
        for suffix in ["_fbx_fix","_fbx"]:
            (self.root/"hero"/("hero"+suffix+".glb")).write_bytes(b"clip")
        with patch.object(finish_api,"blender",side_effect=RuntimeError("test")):
            self.assertEqual(run(),"motionFailed")
        def scan(t,folder,phase):
            self.assertEqual(phase,"motion")
            self.assertEqual([Path(p).stem for p in finish_api.read(folder/"clips.json")],
                             ["hero_fbx","hero_fbx_fix"])
            report=dict(clips=1,poses=10,flagged=0,rest=0,tested=100,hits=[])
            (folder/"motion.json").write_text(json.dumps(report),encoding="utf8")
        with patch.object(finish_api,"blender",side_effect=scan):
            self.assertEqual(run(),"motionReady")
        self.assertIsNone(stats["motion"]["worst"])
        finish_api.result(out,stats,src)
        with zipfile.ZipFile(out/"armor.zip") as archive:
            self.assertEqual(archive.read("result.mask.json"),b"[[0,0,1]]")
            self.assertEqual(json.loads(archive.read("motion.json"))["poses"],10)
            self.assertNotIn("clips.json",archive.namelist())

    def test_cancel_before_start(self):
        src=self.root/'input.glb'
        src.write_bytes(b'original')
        self.api.post('/api/equip/finish',json={'path':str(src)})
        task=self.queue.last
        task.cancel.set()
        from tasks import Cancelled
        with self.assertRaises(Cancelled):
            task.fn(task)
        self.assertEqual(src.read_bytes(),b'original')

if __name__=='__main__':
    unittest.main()
