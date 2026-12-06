using UnityEngine;

/// <summary>Smoothly follows a target on X/Y, snapping to the pixel grid to avoid shimmering.</summary>
public class CameraFollow2D : MonoBehaviour
{
    public Transform target;
    public Vector2 offset = new Vector2(0f, 1f);
    public float smoothTime = 0.12f;
    [Tooltip("Same as the sprites' Pixels Per Unit; 0 disables pixel snapping.")]
    public float pixelsPerUnit = 32f;

    Vector3 velocity;

    void LateUpdate()
    {
        if (target == null) return;
        var goal = new Vector3(target.position.x + offset.x, target.position.y + offset.y, transform.position.z);
        var p = Vector3.SmoothDamp(transform.position, goal, ref velocity, smoothTime);
        if (pixelsPerUnit > 0f)
        {
            p.x = Mathf.Round(p.x * pixelsPerUnit) / pixelsPerUnit;
            p.y = Mathf.Round(p.y * pixelsPerUnit) / pixelsPerUnit;
        }
        transform.position = p;
    }
}
