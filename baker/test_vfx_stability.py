"""Run: python -m unittest test_vfx_stability (uses the installed donor bank, no target pack)."""
import unittest
import numpy as np
from pathlib import Path
from tempfile import TemporaryDirectory

from bake_from_ir import _compile_emitters_and_wrappers, _one_shot_em_life
from pfh5 import write_standalone_pfh5
from wh3_true_preview import load_vfx_scene_from_pack
import l2_timing as timing
import vfx_stability as stability


class Stability(unittest.TestCase):
    def test_clock_and_windows(self):
        for seconds in (.017,.033,.045,.067,.1,1.,5.):
            for moving in (False,True):
                w,_=_one_shot_em_life(seconds,moving,.008)
                self.assertLess(w,seconds)
                self.assertLessEqual(w,stability.max_window(seconds, moving))
                if seconds>=.045:self.assertGreaterEqual(w,1/30)
        model={'materials':{'m':{'shader':stability.CLOCKS[0]}},'meshes':{'box':{'material_id':'m'}}}
        e=dict(name='breath',mesh_id='box',life_time=109/30,alpha_curve=[[0,.01],[1,.99]])
        model['rigid_emitters']=[e]
        self.assertEqual(stability.schedule(model),([e],[]))
        e['alpha_curve']=[[0,1]]
        with self.assertRaises(ValueError):stability.schedule(model)

    def test_action_windows(self):
        import sys
        from unittest.mock import patch
        script_dir = Path(__file__).resolve().parents[1]/"skills"/"wh3-action-vfx-from-pack"/"scripts"
        with patch.object(sys, "path", [str(script_dir), *sys.path]):
            from action_gates import check_emitter
        import vfx_xml_compiler as vx
        m = self.scene()
        m['decal_emitters'] = [stability.ground_decal('fixed','proof','soil',.05,1,7)]
        assets,libs,_=_compile_emitters_and_wrappers(m,{'soil':'vfx/test/soil.dds'},{})
        xml = vx.parse_wh3_vfx_xml(assets['vfx'+chr(92)+libs[0]+'.xml'])
        em = xml.find('vfx/emitters/*')
        self.assertTrue(check_emitter(em))
        for prop in em.findall("./ranged_property[@name='LifeTime']"):
            prop.set('max','0.076')
        with self.assertRaisesRegex(ValueError,'EmLife'):
            check_emitter(em)

    def test_ground(self):
        self.assertTrue(stability.mesh_risk({},[[-10,.026,-5],[10,.026,5]],'stock'))
        self.assertFalse(stability.mesh_risk({},[[-10,.026,-5],[10,2,5]],'stock'))
        tex=np.zeros((256,256,4))
        tex[100:155,100:155,3]=1.
        self.assertIsNone(stability.texture_error(tex,{}))
        tex[0,15,3]=1.
        self.assertTrue(stability.texture_error(tex,{}))
        for hot in (True,False):
            e=stability.ground_decal('ground','proof','soil',.05,.65,7.,[2,0,3],hot)
            m=self.scene()
            m['decal_emitters']=[e]
            res,emitters=self.readback(m)
            self.assertFalse(res.stability['issues'])
            em=emitters[0]
            self.assertEqual(em.render_pass,stability.DECALS[int(hot)])
            self.assertTrue(em.follows_terrain)
            self.assertTrue(em.spawns_on_terrain)
            p=em.simulate_particles(.3)[0]
            np.testing.assert_allclose(p['pos'][[0,2]],[2,3],atol=.001)
            np.testing.assert_allclose(p['scale'][:2],[7,7],atol=.001)
            self.assertGreater(p['alpha'],.9)

    def test_stationary_decal_rejects_inherited_trail(self):
        import vfx_xml_compiler as vx
        from wh3_true_preview import ParsedEmitter,parse_ca_curve
        for hot in (True,False):
            m=self.scene()
            m['decal_emitters']=[stability.ground_decal('fixed','proof','soil',.05,1,7,emissive=hot)]
            assets,libs,_=_compile_emitters_and_wrappers(m,{'soil':'vfx/test/soil.dds'},{})
            lib=vx.parse_wh3_vfx_xml(assets['vfx'+chr(92)+libs[0]+'.xml']).find('vfx')
            em,bc,rs=[lib.find(n+'/*') for n in ('emitters','behaviour_chains','effect_render_stacks')]
            self.assertFalse(em.findall("./property[@name='SpawnSpacing']"))
            self.assertIsNone(stability.xml_decal(em,rs,parse_ca_curve))
            vx.set_prop(em,'SpawnSpacing',value='5.00')
            self.assertIn('SpawnSpacing',stability.xml_decal(em,rs,parse_ca_curve))
            old=ParsedEmitter('fixed',em.get('type'),em,bc,rs)
            self.assertFalse(old.simulate_particles(.3))
            self.assertIn('SpawnSpacing',timing.continuity([old])['issues'][0])

    def scene(self):
        return dict(meta={'effect_id':'proof','prefix':'hl'},
                    host_binding={'wrappers':[dict(vfx_key='proof',library_base='proof_lib',terrain_attach='none')]},
                    meshes={'sample':dict(material_id='m')},materials={'m':dict(shader='hl_sf9_volume_r2')})

    def readback(self,m):
        assets,_,keys=_compile_emitters_and_wrappers(m,{'soil':'vfx/test/soil.dds'},{'sample':'vfx/test/box.wsmodel'})
        with TemporaryDirectory() as td:
            path=Path(td)/'only.pack'
            write_standalone_pfh5(str(path),assets)
            result=load_vfx_scene_from_pack(str(path),keys)
            result[0].vanilla.close()
            return result

    def test_pump_and_blank(self):
        for life in (1/30,2/30):
            m=self.scene()
            m['rigid_emitters']=[dict(name=f'cloud_f{i:03d}_01',wrapper_vfx_key='proof',mesh_id='sample',
                start_time=.1+i/30,life_time=life,terrain_attach='none',window_sec=.008,
                alpha_curve=[[0,0],[.5,1],[1,0]],continuous_layer='dust') for i in range(22)]
            res,es=self.readback(m)
            check=timing.continuity(es,m)
            self.assertFalse(check['issues'])
            self.assertEqual(check['tracks'][0]['empty'],0)
            for e,spec in zip(es,m['rigid_emitters']):
                e.start_time=spec['start_time']
                e.particle_life_min=life
                e.alpha_curves={'alpha_min':spec['alpha_curve']}
            before=timing.continuity(es,m)
            self.assertTrue(before['issues'])
            if life==1/30:self.assertGreater(before['tracks'][0]['empty'],0)
            else:self.assertGreater(before['tracks'][0]['alpha_dip'],.20)

    def test_repeated_not_single(self):
        for seq,expected in [([0,255,0,0,0,0],False),([0,255]*5,True)]:
            meter=timing.FlashMeter()
            for i,c in enumerate(seq):meter.add(np.full((16,16,3),c),i)
            self.assertEqual(meter.repeated(60),expected)

if __name__=='__main__':unittest.main()
