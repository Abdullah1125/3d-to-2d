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

        void LateUpdate()
        {
            if (shadow == null || source == null) return;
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
            root.localScale = new Vector3(1f, length * Mathf.Sign(s.y == 0 ? 1 : s.y), 1f);
            shadow.transform.localRotation = Quaternion.Euler(0f, 0f, -angle * Mathf.Sign(s.x == 0 ? 1 : s.x));
            root.localPosition = new Vector3(0f, 0f, 0.01f);
        }
    }
}
