using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using UnityEditor;
using UnityEditor.Animations;
using UnityEditor.U2D.Sprites;
using UnityEngine;

namespace BoneToPix.Editor
{
    /// <summary>
    /// Fully automatic import of BoneToPix output:
    ///  1. textures listed in a *.bonetopix.json get pixel-art import settings and are sliced,
    ///  2. normal maps are attached as the _NormalMap secondary texture (URP 2D lights),
    ///  3. one AnimationClip per clip + an AnimatorController are created/updated in place
    ///     (GUIDs are kept, so prefabs and scenes referencing them never break).
    /// </summary>
    public class BoneToPixImporter : AssetPostprocessor
    {
        public const string EventFunction = "OnBoneToPixEvent";
        public const string NormalMapName = "_NormalMap";

        // ------------------------------------------------------------ textures

        void OnPreprocessTexture()
        {
            var m = BoneToPixManifest.FindFor(assetPath, out var clip, out var isNormal);
            if (m == null) return;
            var ti = (TextureImporter)assetImporter;

            // Pixel art: point, no mips (crisp). HD/toon: mipmaps + trilinear, otherwise the sprite
            // aliases into jagged "pixels" whenever it is drawn smaller than its texture.
            ti.mipmapEnabled = m.IsSmooth;
            ti.filterMode = m.IsSmooth ? FilterMode.Trilinear : FilterMode.Point;
            if (m.IsSmooth)
            {
                ti.mipmapFilter = TextureImporterMipFilter.KaiserFilter; // sharper than box
                ti.anisoLevel = 1;
            }
            ti.textureCompression = TextureImporterCompression.Uncompressed;
            ti.wrapMode = TextureWrapMode.Clamp;
            ti.npotScale = TextureImporterNPOTScale.None;
            ti.maxTextureSize = 8192; // Unity's default 2048 would shrink HD sheets (blurry + wrong slices)
            ti.alphaIsTransparency = !isNormal;

            if (isNormal)
            {
                // Already encoded as rgb = n * 0.5 + 0.5 in tangent (= camera) space.
                ti.textureType = TextureImporterType.NormalMap;
                ti.convertToNormalmap = false;
                ti.sRGBTexture = false;
                return;
            }

            ti.textureType = TextureImporterType.Sprite;
            ti.spriteImportMode = SpriteImportMode.Multiple;
            ti.spritePixelsPerUnit = m.pixelsPerUnit;
            ti.sRGBTexture = true;
            var settings = new TextureImporterSettings();
            ti.ReadTextureSettings(settings);
            settings.spriteMeshType = SpriteMeshType.FullRect; // exact quads, no outline mesh jitter
            settings.spriteExtrude = 0;
            ti.SetTextureSettings(settings);

            ApplySlices(ti, m, clip);
        }

        static void ApplySlices(TextureImporter ti, BoneToPixManifest m, BoneToPixManifest.Clip clip)
        {
            var factory = new SpriteDataProviderFactories();
            factory.Init();
            var dp = factory.GetSpriteEditorDataProviderFromObject(ti);
            dp.InitSpriteEditorDataProvider();

            var pivot = new Vector2(m.pivot.x, m.pivot.y);
            var rects = new List<SpriteRect>();
            for (int i = 0; i < clip.frames.Length; i++)
            {
                var f = clip.frames[i];
                var name = $"{clip.name}_{i}";
                rects.Add(new SpriteRect
                {
                    name = name,
                    rect = new Rect(f.x, f.y, f.w, f.h),
                    alignment = SpriteAlignment.Custom,
                    pivot = pivot,
                    border = Vector4.zero,
                    spriteID = StableGuid(ti.assetPath + "|" + name),
                });
            }
            dp.SetSpriteRects(rects.ToArray());

            var names = dp.GetDataProvider<ISpriteNameFileIdDataProvider>();
            if (names != null)
                names.SetNameFileIdPairs(rects.Select(r => new SpriteNameFileIdPair(r.name, r.spriteID)));

            dp.Apply();
        }

        static GUID StableGuid(string key)
        {
            using (var md5 = MD5.Create())
            {
                var h = md5.ComputeHash(Encoding.UTF8.GetBytes(key));
                return new GUID(string.Concat(h.Select(b => b.ToString("x2"))));
            }
        }

        // ------------------------------------------------------------ manifest -> clips

        static readonly HashSet<string> Pending = new HashSet<string>();

        static void OnPostprocessAllAssets(string[] imported, string[] deleted, string[] moved, string[] movedFrom)
        {
            foreach (var p in imported)
            {
                if (BoneToPixManifest.IsManifestPath(p)) Pending.Add(p);
            }
            if (Pending.Count == 0) return;
            // Defer: nested imports inside a postprocess callback are not allowed.
            EditorApplication.delayCall -= FlushPending;
            EditorApplication.delayCall += FlushPending;
        }

        static void FlushPending()
        {
            var list = Pending.ToList();
            Pending.Clear();
            foreach (var p in list) Build(p);
        }

        [MenuItem("Tools/BoneToPix/Rebuild All Imported Characters")]
        public static void RebuildAll()
        {
            foreach (var guid in AssetDatabase.FindAssets("t:TextAsset"))
            {
                var p = AssetDatabase.GUIDToAssetPath(guid);
                if (BoneToPixManifest.IsManifestPath(p))
                {
                    foreach (var c in BoneToPixManifest.Load(p)?.clips ?? new BoneToPixManifest.Clip[0])
                        AssetDatabase.ImportAsset(Path.GetDirectoryName(p) + "/" + c.texture, ImportAssetOptions.ForceUpdate);
                    Build(p);
                }
            }
        }

        public static void Build(string manifestPath)
        {
            var m = BoneToPixManifest.Load(manifestPath);
            if (m == null) return;
            var dir = Path.GetDirectoryName(manifestPath).Replace('\\', '/');
            var animDir = dir + "/Animations";
            if (!AssetDatabase.IsValidFolder(animDir))
                AssetDatabase.CreateFolder(dir, "Animations");

            var built = new List<AnimationClip>();
            AssetDatabase.StartAssetEditing();
            try
            {
                foreach (var c in m.clips)
                {
                    var texPath = dir + "/" + c.texture;
                    EnsureTextureReady(texPath, m, c, dir);
                }
            }
            finally
            {
                AssetDatabase.StopAssetEditing();
            }

            foreach (var c in m.clips)
            {
                var texPath = dir + "/" + c.texture;
                var sprites = AssetDatabase.LoadAllAssetsAtPath(texPath).OfType<Sprite>()
                    .ToDictionary(s => s.name);
                var frames = new List<Sprite>();
                for (int i = 0; i < c.frames.Length; i++)
                {
                    if (sprites.TryGetValue($"{c.name}_{i}", out var s)) frames.Add(s);
                }
                if (frames.Count != c.frames.Length)
                {
                    Debug.LogWarning($"BoneToPix: {texPath} has {frames.Count}/{c.frames.Length} sprites, reimporting");
                    AssetDatabase.ImportAsset(texPath, ImportAssetOptions.ForceUpdate);
                    sprites = AssetDatabase.LoadAllAssetsAtPath(texPath).OfType<Sprite>().ToDictionary(s => s.name);
                    frames = Enumerable.Range(0, c.frames.Length)
                        .Select(i => sprites.TryGetValue($"{c.name}_{i}", out var s) ? s : null)
                        .Where(s => s != null).ToList();
                }
                if (frames.Count == 0) continue;
                built.Add(WriteClip($"{animDir}/{c.name}.anim", c, frames));
            }

            if (built.Count > 0)
                WriteController($"{dir}/{m.name}.controller", m, built);
            AssetDatabase.SaveAssets();
            Debug.Log($"BoneToPix: imported '{m.name}' ({built.Count} clips) from {manifestPath}");
            foreach (var c in m.clips.Where(c => c.moveSpeed > 0f))
                Debug.Log($"BoneToPix: '{c.name}' was baked in place; move the character at {c.moveSpeed:0.##} units/s " +
                          "(PlayerController2D > Run Speed) so the feet do not slide.");
        }

        static void EnsureTextureReady(string texPath, BoneToPixManifest m, BoneToPixManifest.Clip c, string dir)
        {
            var ti = AssetImporter.GetAtPath(texPath) as TextureImporter;
            if (ti == null) return;
            if (string.IsNullOrEmpty(c.normalTexture)) return;
            var normal = AssetDatabase.LoadAssetAtPath<Texture2D>(dir + "/" + c.normalTexture);
            if (normal == null) return;

            var factory = new SpriteDataProviderFactories();
            factory.Init();
            var dp = factory.GetSpriteEditorDataProviderFromObject(ti);
            dp.InitSpriteEditorDataProvider();
            var sec = dp.GetDataProvider<ISecondaryTextureDataProvider>();
            if (sec == null) return;
            var cur = sec.textures ?? new SecondarySpriteTexture[0];
            if (cur.Any(t => t.name == NormalMapName && t.texture == normal)) return;
            sec.textures = cur.Where(t => t.name != NormalMapName)
                .Append(new SecondarySpriteTexture { name = NormalMapName, texture = normal }).ToArray();
            dp.Apply();
            ti.SaveAndReimport();
        }

        static AnimationClip WriteClip(string path, BoneToPixManifest.Clip c, List<Sprite> frames)
        {
            var clip = AssetDatabase.LoadAssetAtPath<AnimationClip>(path);
            bool isNew = clip == null;
            if (isNew) clip = new AnimationClip();

            clip.frameRate = c.fps;
            var binding = EditorCurveBinding.PPtrCurve("", typeof(SpriteRenderer), "m_Sprite");
            var keys = new ObjectReferenceKeyframe[frames.Count + 1];
            float dt = 1f / Mathf.Max(c.fps, 0.01f);
            for (int i = 0; i < frames.Count; i++)
                keys[i] = new ObjectReferenceKeyframe { time = i * dt, value = frames[i] };
            // Hold the last frame for its full duration.
            keys[frames.Count] = new ObjectReferenceKeyframe { time = frames.Count * dt - 0.0001f, value = frames[frames.Count - 1] };
            AnimationUtility.SetObjectReferenceCurve(clip, binding, keys);

            var settings = AnimationUtility.GetAnimationClipSettings(clip);
            settings.loopTime = c.loop;
            AnimationUtility.SetAnimationClipSettings(clip, settings);

            var events = (c.events ?? new BoneToPixManifest.Event[0]).Select(e => new AnimationEvent
            {
                time = Mathf.Clamp(e.frame, 0, frames.Count - 1) * dt,
                functionName = EventFunction,
                stringParameter = e.name,
            }).ToArray();
            AnimationUtility.SetAnimationEvents(clip, events);

            if (isNew) AssetDatabase.CreateAsset(clip, path);
            else EditorUtility.SetDirty(clip);
            return clip;
        }

        static void WriteController(string path, BoneToPixManifest m, List<AnimationClip> clips)
        {
            var ctrl = AssetDatabase.LoadAssetAtPath<AnimatorController>(path)
                       ?? AnimatorController.CreateAnimatorControllerAtPath(path);
            var sm = ctrl.layers[0].stateMachine;
            var existing = sm.states.Select(s => s.state).ToList();
            int i = existing.Count;
            foreach (var clip in clips)
            {
                var st = existing.FirstOrDefault(s => s.name == clip.name);
                if (st == null)
                {
                    st = sm.AddState(clip.name, new Vector3(300, 60 * i++, 0));
                    existing.Add(st);
                }
                st.motion = clip; // artist-made transitions/parameters are left untouched
            }
            RemoveStaleStates(path, sm, clips, existing);
            if (sm.defaultState == null)
                sm.defaultState = existing.FirstOrDefault(s => s.name.ToLowerInvariant().Contains("idle")) ?? existing.FirstOrDefault();
            AddLocomotion(ctrl, sm, existing);
            EditorUtility.SetDirty(ctrl);
        }

        /// <summary>
        /// Drop states left over from an earlier bake (e.g. "idle_right" after re-baking as 4 directions
        /// "idle_e"): their sheets were deleted, so they would show no sprite. Only states whose clip
        /// lives in this character's Animations folder (or is missing) are touched; the .anim files of
        /// removed states are deleted too.
        /// </summary>
        static void RemoveStaleStates(string controllerPath, AnimatorStateMachine sm, List<AnimationClip> current,
                                      List<AnimatorState> existing)
        {
            var animDir = System.IO.Path.GetDirectoryName(controllerPath).Replace('\\', '/') + "/Animations/";
            var live = new HashSet<AnimationClip>(current);
            foreach (var st in existing.ToList())
            {
                var clip = st.motion as AnimationClip;
                bool ours = clip != null && AssetDatabase.GetAssetPath(clip).StartsWith(animDir);
                if (!ours || live.Contains(clip)) continue; // artist-made states are never touched
                if (sm.defaultState == st) sm.defaultState = null;
                foreach (var other in existing)
                    foreach (var t in other.transitions.Where(t => t.destinationState == st).ToList())
                        other.RemoveTransition(t);
                sm.RemoveState(st);
                existing.Remove(st);
                if (ours && !AnyControllerUses(clip, controllerPath))
                    AssetDatabase.DeleteAsset(AssetDatabase.GetAssetPath(clip));
                Debug.Log($"BoneToPix: removed old state '{st.name}' (not in the latest bake).");
            }
        }

        static bool AnyControllerUses(AnimationClip clip, string exceptPath)
        {
            foreach (var guid in AssetDatabase.FindAssets("t:AnimatorController"))
            {
                var p = AssetDatabase.GUIDToAssetPath(guid);
                if (p == exceptPath) continue;
                var c = AssetDatabase.LoadAssetAtPath<AnimatorController>(p);
                if (c != null && c.animationClips.Contains(clip)) return true;
            }
            return false;
        }

        public const string SpeedParam = "Speed";
        static readonly string[] MoveNames = { "run", "walk", "jog", "sprint" };

        /// <summary>
        /// idle_X &lt;-&gt; run_X transitions driven by a float "Speed" parameter, added once
        /// (only when the idle state has no transition to the move state yet).
        /// </summary>
        static void AddLocomotion(AnimatorController ctrl, AnimatorStateMachine sm, List<AnimatorState> states)
        {
            foreach (var idle in states.Where(s => s.name.ToLowerInvariant().Contains("idle")))
            {
                // same direction suffix: "idle_right" pairs with "runs_right", "run_01_right", ...
                int us = idle.name.LastIndexOf('_');
                var suffix = us >= 0 ? idle.name.Substring(us) : "";
                var move = states.FirstOrDefault(s => s != idle && s.name.EndsWith(suffix)
                    && MoveNames.Any(n => s.name.ToLowerInvariant().Contains(n)));
                if (move == null || idle.transitions.Any(t => t.destinationState == move)) continue;

                if (!ctrl.parameters.Any(p => p.name == SpeedParam))
                    ctrl.AddParameter(SpeedParam, AnimatorControllerParameterType.Float);

                var go = idle.AddTransition(move);
                go.hasExitTime = false;
                go.duration = 0f; // pixel art: snap, never blend
                go.AddCondition(AnimatorConditionMode.Greater, 0.1f, SpeedParam);

                var back = move.AddTransition(idle);
                back.hasExitTime = false;
                back.duration = 0f;
                back.AddCondition(AnimatorConditionMode.Less, 0.1f, SpeedParam);
            }
        }
    }
}
