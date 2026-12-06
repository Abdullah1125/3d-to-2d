using UnityEngine;

namespace BoneToPix
{
    /// <summary>
    /// Soft oval shadow on the ground under the character. Follows the feet, shrinks and
    /// fades while jumping. No assets needed: the texture is generated in code.
    /// </summary>
    [DisallowMultipleComponent]
    public class BoneToPixBlobShadow : MonoBehaviour
    {
        [Tooltip("Shadow width in world units. 0 = from the sprite width.")]
        public float width = 0f;
        [Range(0f, 1f)] public float opacity = 0.45f;
        public Color color = new Color(0.08f, 0.05f, 0.12f);
        [Tooltip("Side-view games: look for ground below and stick the shadow to it. " +
                 "Off (top-down / isometric games): the shadow always sits at the feet.")]
        public bool findGround = true;
        [Tooltip("How far down to look for ground.")]
        public float maxDistance = 6f;
        [Tooltip("Height at which the shadow has faded out.")]
        public float fadeHeight = 3f;

        SpriteRenderer shadow, owner;
        Collider2D[] ownColliders;
        static Sprite blob;
        readonly RaycastHit2D[] hits = new RaycastHit2D[8];

        void OnEnable()
        {
            owner = GetComponent<SpriteRenderer>();
            ownColliders = GetComponentsInChildren<Collider2D>();
            if (shadow == null)
            {
                var go = new GameObject("Blob Shadow") { hideFlags = HideFlags.DontSave };
                go.transform.SetParent(transform, false);
                shadow = go.AddComponent<SpriteRenderer>();
                shadow.sprite = BlobSprite();
            }
            shadow.enabled = true;
        }

        void OnDisable()
        {
            if (shadow != null) shadow.enabled = false;
        }

        void OnDestroy()
        {
            if (shadow != null) Destroy(shadow.gameObject);
        }

        void LateUpdate()
        {
            if (shadow == null) return;
            var origin = (Vector2)transform.position + Vector2.up * 0.05f;
            int n = !findGround ? 0 : Physics2D.Raycast(origin, Vector2.down, new ContactFilter2D { useTriggers = false }, hits, maxDistance);
            RaycastHit2D? ground = null;
            for (int i = 0; i < n; i++)
            {
                if (System.Array.IndexOf(ownColliders, hits[i].collider) >= 0) continue;
                ground = hits[i];
                break;
            }
            float groundY;
            if (!findGround || ground == null)
            {
                // top-down / no gravity: the pivot is the feet, the shadow lives there
                groundY = transform.position.y;
            }
            else groundY = ground.Value.point.y;
            shadow.enabled = true;

            float h = Mathf.Max(0f, transform.position.y - groundY);
            float k = Mathf.Clamp01(1f - h / Mathf.Max(fadeHeight, 0.01f));
            float w = width > 0f ? width : (owner != null && owner.sprite != null ? owner.sprite.bounds.size.x * 0.7f : 1f);
            w *= Mathf.Lerp(0.5f, 1f, k);

            var t = shadow.transform;
            t.position = new Vector3(transform.position.x, groundY + 0.02f, transform.position.z);
            var ls = transform.lossyScale;
            t.localScale = new Vector3(w / Mathf.Max(Mathf.Abs(ls.x), 1e-4f), w * 0.22f / Mathf.Max(Mathf.Abs(ls.y), 1e-4f), 1f);
            var c = color; c.a = opacity * k;
            shadow.color = c;
            if (owner != null)
            {
                shadow.sortingLayerID = owner.sortingLayerID;
                shadow.sortingOrder = owner.sortingOrder - 1;
                shadow.sharedMaterial = owner.sharedMaterial;
            }
        }

        // 1x1 world unit soft oval
        static Sprite BlobSprite()
        {
            if (blob != null) return blob;
            const int W = 64, H = 64;
            var tex = new Texture2D(W, H, TextureFormat.RGBA32, false) { wrapMode = TextureWrapMode.Clamp, hideFlags = HideFlags.DontSave };
            var px = new Color32[W * H];
            for (int y = 0; y < H; y++)
            for (int x = 0; x < W; x++)
            {
                float dx = (x + 0.5f) / W * 2f - 1f, dy = (y + 0.5f) / H * 2f - 1f;
                float d = Mathf.Sqrt(dx * dx + dy * dy);
                float a = Mathf.Clamp01(1f - d);
                a = a * a * (3f - 2f * a); // smoothstep falloff
                px[y * W + x] = new Color32(255, 255, 255, (byte)(a * 255));
            }
            tex.SetPixels32(px);
            tex.Apply();
            blob = Sprite.Create(tex, new Rect(0, 0, W, H), new Vector2(0.5f, 0.5f), W);
            blob.hideFlags = HideFlags.DontSave;
            return blob;
        }
    }
}
