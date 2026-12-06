using UnityEngine;

namespace BoneToPix
{
    /// <summary>
    /// Silhouette drop shadow for top-down / 3-4 view sprites: a dark copy of the current
    /// sprite (follows the animation and flipX), leaned and flattened onto the ground from the feet.
    /// Works because BoneToPix sprites have their pivot at the feet.
    /// </summary>
    [ExecuteAlways]
    [DisallowMultipleComponent]
    [RequireComponent(typeof(SpriteRenderer))]
    public class BoneToPixSpriteShadow : MonoBehaviour
    {
        [Tooltip("Direction the shadow falls, in degrees (0 = straight up/behind, 45 = up-right, -45 = up-left, 180 = down/front).")]
        [Range(-180f, 180f)] public float angle = 35f;
        [Tooltip("Optional: a light / sun object. The shadow then points away from it and gets longer as it gets farther.")]
        public Transform followLight;
        [Tooltip("With followLight: distance at which the shadow reaches 'length'.")]
        public float lightReach = 4f;
        [Tooltip("Shadow length relative to the character height.")]
        [Range(0.1f, 1.5f)] public float length = 0.55f;
        [Range(0f, 1f)] public float opacity = 0.4f;
        public Color color = new Color(0.08f, 0.05f, 0.12f);
        [Tooltip("Sorting order offset relative to the character (negative = behind).")]
        public int sortingOffset = -1;

        SpriteRenderer source, shadow;
        Transform root;

        void OnEnable()
        {
            source = GetComponent<SpriteRenderer>();
            // root squashes (scale y = length), child leans (rotation): together a shear onto the ground
            var rootGo = new GameObject("BoneToPix Shadow") { hideFlags = HideFlags.HideAndDontSave };
            root = rootGo.transform;
            root.SetParent(transform, false);
            var child = new GameObject("Silhouette") { hideFlags = HideFlags.HideAndDontSave };
            child.transform.SetParent(root, false);
            shadow = child.AddComponent<SpriteRenderer>();
            LateUpdate();
        }

        void OnDisable()
        {
            if (root == null) return;
            if (Application.isPlaying) Destroy(root.gameObject);
            else DestroyImmediate(root.gameObject);
            root = null;
        }

        void OnValidate() => LateUpdate();

        /// <summary>Angle actually used this frame (manual, or away from followLight).</summary>
        public float CurrentAngle(out float currentLength)
        {
            currentLength = length;
            if (followLight == null) return angle;
            Vector2 away = (Vector2)(transform.position - followLight.position);
            if (away.sqrMagnitude < 1e-6f) return angle;
            currentLength = length * Mathf.Clamp(away.magnitude / Mathf.Max(0.01f, lightReach), 0.3f, 2f);
            return Mathf.Atan2(away.x, away.y) * Mathf.Rad2Deg; // 0 = up, clockwise positive
        }

        void LateUpdate()
        {
            if (shadow == null || source == null || root == null) return;
            shadow.sprite = source.sprite;
            shadow.flipX = source.flipX;
            shadow.flipY = source.flipY;
            shadow.sharedMaterial = source.sharedMaterial; // black tint -> stays black even if lit
            var c = color; c.a = opacity * source.color.a;
            shadow.color = c;
            shadow.sortingLayerID = source.sortingLayerID;
            shadow.sortingOrder = source.sortingOrder + sortingOffset;
            shadow.enabled = source.enabled && source.sprite != null;

            // compensate a flipped/scaled parent so the shadow direction stays in world space
            var s = transform.lossyScale;
            float a = CurrentAngle(out float len);
            root.localScale = new Vector3(1f, len * Mathf.Sign(s.y == 0 ? 1 : s.y), 1f);
            shadow.transform.localRotation = Quaternion.Euler(0f, 0f, -a * Mathf.Sign(s.x == 0 ? 1 : s.x));
            root.localPosition = new Vector3(0f, 0f, 0.01f);
        }

        void OnDrawGizmosSelected()
        {
            // arrow showing where the shadow falls
            float a = CurrentAngle(out float len) * Mathf.Deg2Rad;
            float h = source != null && source.sprite != null ? source.sprite.bounds.max.y : 1f;
            var from = transform.position;
            var to = from + new Vector3(Mathf.Sin(a), Mathf.Cos(a) * len, 0f) * h;
            Gizmos.color = new Color(1f, 0.8f, 0.2f);
            Gizmos.DrawLine(from, to);
            Gizmos.DrawWireSphere(to, 0.05f * h);
        }
    }
}
