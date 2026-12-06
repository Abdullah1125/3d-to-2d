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

            var controller = FindType("PlayerController2D");
            if (controller != null) go.AddComponent(controller);
            else Debug.LogWarning("BoneToPix: PlayerController2D script not found in the project; character will not move.");

            go.transform.position = Vector3.zero;
            EnsureGround();
            EnsureCamera(go.transform);
            return go;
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
            cam.transform.position = new Vector3(0f, 1f, -10f);
            var follow = FindType("CameraFollow2D");
            if (follow == null) return;
            var comp = cam.GetComponent(follow) ?? Undo.AddComponent(cam.gameObject, follow);
            var field = follow.GetField("target");
            if (field != null)
            {
                Undo.RecordObject(comp, "Set Camera Target");
                field.SetValue(comp, target);
            }
        }

        static Type FindType(string typeName) =>
            AppDomain.CurrentDomain.GetAssemblies()
                .Select(a => { try { return a.GetTypes(); } catch { return Type.EmptyTypes; } })
                .SelectMany(t => t)
                .FirstOrDefault(t => t.Name == typeName && typeof(Component).IsAssignableFrom(t));
    }
}
