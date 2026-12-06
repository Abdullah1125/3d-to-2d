using System;
using System.Linq;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;

namespace BoneToPix.Editor
{
    /// <summary>
    /// Right-click a BoneToPix AnimatorController > "BoneToPix/Create Character in Scene":
    /// SpriteRenderer + Animator + Rigidbody2D + CapsuleCollider2D + event receiver,
    /// plus "PlayerController2D" / "CameraFollow2D" when those scripts exist in the project,
    /// and a simple ground if the scene has none.
    /// </summary>
    public static class BoneToPixCharacterBuilder
    {
        const string MenuPath = "Assets/BoneToPix/Create Character in Scene";

        [MenuItem(MenuPath, true)]
        static bool Validate() => Selection.activeObject is AnimatorController;

        [MenuItem(MenuPath, false, 30)]
        public static void CreateFromSelection()
        {
            var ctrl = Selection.activeObject as AnimatorController;
            if (ctrl == null) return;
            var go = Create(ctrl);
            Selection.activeGameObject = go;
            EditorGUIUtility.PingObject(go);
        }

        public static GameObject Create(AnimatorController ctrl)
        {
            var name = ctrl.name;
            var go = new GameObject(name);
            Undo.RegisterCreatedObjectUndo(go, "Create BoneToPix Character");

            var sprite = FirstSprite(ctrl);
            var sr = go.AddComponent<SpriteRenderer>();
            sr.sprite = sprite;
            var lit = SpriteLitMaterial();
            if (lit != null) sr.sharedMaterial = lit; // lit by 2D lights, uses the _NormalMap secondary texture

            var anim = go.AddComponent<Animator>();
            anim.runtimeAnimatorController = ctrl;

            var rb = go.AddComponent<Rigidbody2D>();
            rb.freezeRotation = true;
            rb.interpolation = RigidbodyInterpolation2D.Interpolate;
            rb.collisionDetectionMode = CollisionDetectionMode2D.Continuous;

            var col = go.AddComponent<CapsuleCollider2D>();
            if (sprite != null)
            {
                // Pivot is at the feet: collider sits on top of it, a bit narrower than the sprite.
                var b = sprite.bounds;
                float h = b.max.y; // from the feet up
                float w = Mathf.Min(b.size.x * 0.45f, h * 0.5f);
                col.size = new Vector2(w, h * 0.95f);
                col.offset = new Vector2(0f, h * 0.95f * 0.5f);
            }

            go.AddComponent<BoneToPixEventReceiver>();
            go.AddComponent<BoneToPixBlobShadow>();

            var controller = FindType("PlayerController2D");
            if (controller != null) go.AddComponent(controller);
            else Debug.LogWarning("BoneToPix: PlayerController2D script not found in the project; character will not move.");

            go.transform.position = Vector3.zero;
            EnsureGround();
            EnsureCamera(go.transform);
            EnsureLights(go.transform);
            return go;
        }

        // ------------------------------------------------------------ 2D lights

        const string Light2DTypeName = "UnityEngine.Rendering.Universal.Light2D";
        // Serialized enum values of URP's Light2D
        const int LightTypePoint = 3, LightTypeGlobal = 4, NormalMapAccurate = 1;

        [MenuItem("Tools/BoneToPix/Add Normal-Mapped Light To Selection")]
        public static void AddLightToSelection()
        {
            var t = Selection.activeTransform;
            if (t == null) { Debug.LogWarning("BoneToPix: select your character first."); return; }
            EnsureLights(t, forcePoint: true);
        }

        static Material SpriteLitMaterial()
        {
            foreach (var guid in AssetDatabase.FindAssets("Sprite-Lit-Default t:Material"))
            {
                var m = AssetDatabase.LoadAssetAtPath<Material>(AssetDatabase.GUIDToAssetPath(guid));
                if (m != null && m.name == "Sprite-Lit-Default") return m;
            }
            return null;
        }

        static void EnsureLights(Transform character, bool forcePoint = false)
        {
            var lightType = FindType(Light2DTypeName, byFullName: true);
            if (lightType == null)
            {
                Debug.LogWarning("BoneToPix: URP 2D (Light2D) not found; skipping lights.");
                return;
            }
#if UNITY_2022_2_OR_NEWER
            var all = UnityEngine.Object.FindObjectsByType(lightType, FindObjectsSortMode.None);
#else
            var all = UnityEngine.Object.FindObjectsOfType(lightType);
#endif
            bool hasGlobal = all.Any(l => LightTypeOf(l) == LightTypeGlobal);
            if (!hasGlobal)
            {
                var g = new GameObject("Global Light 2D");
                Undo.RegisterCreatedObjectUndo(g, "Create Global Light 2D");
                var gl = g.AddComponent(lightType);
                Configure(gl, LightTypeGlobal, intensity: 0.6f, normalMaps: false, radius: 0f, color: Color.white);
            }
            bool hasPoint = all.Any(l => LightTypeOf(l) == LightTypePoint);
            if (hasPoint && !forcePoint) return;

            var p = new GameObject("Normal Map Light");
            Undo.RegisterCreatedObjectUndo(p, "Create Normal Map Light");
            p.transform.SetParent(character, false);
            p.transform.localPosition = new Vector3(-1.2f, 2.2f, 0f); // above-left of the character, moves with it
            var pl = p.AddComponent(lightType);
            Configure(pl, LightTypePoint, intensity: 1.6f, normalMaps: true, radius: 5f, color: new Color(1f, 0.85f, 0.65f));
            Selection.activeGameObject = p;
            Debug.Log("BoneToPix: added a point light with normal maps. Lower the Global Light 2D intensity (~0.4) for a stronger effect.");
        }

        static int LightTypeOf(UnityEngine.Object light)
        {
            var so = new SerializedObject(light);
            var prop = so.FindProperty("m_LightType");
            return prop != null ? prop.intValue : -1;
        }

        static void Configure(Component light, int type, float intensity, bool normalMaps, float radius, Color color)
        {
            var so = new SerializedObject(light);
            void SetInt(string n, int v) { var pr = so.FindProperty(n); if (pr != null) pr.intValue = v; }
            void SetFloat(string n, float v) { var pr = so.FindProperty(n); if (pr != null) pr.floatValue = v; }
            SetInt("m_LightType", type);
            SetFloat("m_Intensity", intensity);
            var c = so.FindProperty("m_Color");
            if (c != null) c.colorValue = color;
            if (radius > 0f)
            {
                SetFloat("m_PointLightOuterRadius", radius);
                SetFloat("m_PointLightInnerRadius", radius * 0.15f);
            }
            if (normalMaps)
            {
                SetInt("m_NormalMapQuality", NormalMapAccurate);
                SetFloat("m_NormalMapDistance", 1.5f);
            }
            so.ApplyModifiedProperties();
        }

        static Sprite FirstSprite(AnimatorController ctrl)
        {
            var clips = ctrl.animationClips;
            var clip = clips.FirstOrDefault(c => c.name.StartsWith("idle")) ?? clips.FirstOrDefault();
            if (clip == null) return null;
            foreach (var binding in AnimationUtility.GetObjectReferenceCurveBindings(clip))
            {
                var keys = AnimationUtility.GetObjectReferenceCurve(clip, binding);
                if (keys.Length > 0 && keys[0].value is Sprite s) return s;
            }
            return null;
        }

        static void EnsureGround()
        {
            if (GameObject.Find("Ground") != null) return;
            var ground = new GameObject("Ground");
            Undo.RegisterCreatedObjectUndo(ground, "Create Ground");
            var sr = ground.AddComponent<SpriteRenderer>();
            sr.sprite = AssetDatabase.GetBuiltinExtraResource<Sprite>("UI/Skin/UISprite.psd");
            sr.drawMode = SpriteDrawMode.Sliced;
            sr.size = new Vector2(40f, 1f);
            sr.color = new Color(0.25f, 0.22f, 0.3f);
            var box = ground.AddComponent<BoxCollider2D>();
            box.size = new Vector2(40f, 1f);
            ground.transform.position = new Vector3(0f, -0.5f, 0f);
        }

        static void EnsureCamera(Transform target)
        {
            var cam = Camera.main;
            if (cam == null) return;
            Undo.RecordObject(cam.transform, "Move Camera");
            Undo.RecordObject(cam, "Camera Size");
            var tsr = target.GetComponent<SpriteRenderer>();
            float charH = tsr != null && tsr.sprite != null ? Mathf.Max(0.5f, tsr.sprite.bounds.max.y) : 1.8f;
            if (cam.orthographic)
                cam.orthographicSize = Mathf.Max(1.5f, charH * 1.75f); // character ~30% of screen height
            cam.transform.position = new Vector3(0f, charH * 0.6f, -10f);
            var follow = FindType("CameraFollow2D");
            if (follow == null) return;
            var comp = cam.GetComponent(follow) ?? Undo.AddComponent(cam.gameObject, follow);
            Undo.RecordObject(comp, "Set Camera Target");
            follow.GetField("target")?.SetValue(comp, target);
            // pixel snapping only makes sense for point-filtered pixel art
            var sr = target.GetComponent<SpriteRenderer>();
            var snap = follow.GetField("pixelsPerUnit");
            if (snap != null && sr != null && sr.sprite != null)
                snap.SetValue(comp, sr.sprite.texture.filterMode == FilterMode.Point ? sr.sprite.pixelsPerUnit : 0f);
        }

        static Type FindType(string typeName, bool byFullName = false) =>
            AppDomain.CurrentDomain.GetAssemblies()
                .Select(a => { try { return a.GetTypes(); } catch { return Type.EmptyTypes; } })
                .SelectMany(t => t)
                .FirstOrDefault(t => (byFullName ? t.FullName : t.Name) == typeName && typeof(Component).IsAssignableFrom(t));
    }
}
