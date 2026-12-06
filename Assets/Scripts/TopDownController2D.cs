using BoneToPix;
using UnityEngine;
#if ENABLE_INPUT_SYSTEM
using UnityEngine.InputSystem;
#endif

/// <summary>
/// Top-down / isometric movement for a BoneToPix character baked with 4 or 8 directions.
///   WASD / arrows / gamepad stick : move in 8 directions
///   Left Shift / gamepad East     : walk slowly (uses a "walk" clip if there is one)
///   J / left mouse / gamepad West : attack (if an attack clip exists; movement stops while attacking)
/// Animations are picked automatically by BoneToPixAnimator from the clip names
/// (idle_s, run_ne, attack_w ...); missing directions are mirrored.
/// </summary>
[RequireComponent(typeof(Rigidbody2D))]
public class TopDownController2D : MonoBehaviour
{
    [Header("Movement")]
    public float moveSpeed = 3.5f;
    public float walkSpeed = 1.5f;
    [Tooltip("Squash vertical speed for isometric/3-4 views (1 = none, 0.5 = classic 2:1 isometric).")]
    [Range(0.3f, 1f)] public float verticalSpeedScale = 1f;
    [Tooltip("Seconds to reach full speed / stop (0 = instant).")]
    public float acceleration = 0.06f;

    [Header("Animations (name or category: idle, move, attack ...)")]
    public string idleAnimation = "idle";
    public string moveAnimation = "move";
    public string walkAnimation = "walk";
    public string attackAnimation = "attack";
    public Vector2 startFacing = Vector2.down;

    Rigidbody2D rb;
    BoneToPixAnimator anims;
    Vector2 input, velocity, velocityRef;
    bool walking, attacking;

    public Vector2 Facing => anims != null ? anims.Facing : startFacing;
    public bool IsAttacking => attacking;

    void Awake()
    {
        rb = GetComponent<Rigidbody2D>();
        rb.gravityScale = 0f;
        rb.freezeRotation = true;
        anims = GetComponent<BoneToPixAnimator>();
        if (anims == null) anims = gameObject.AddComponent<BoneToPixAnimator>();
    }

    void Start() => anims.Play(idleAnimation, startFacing);

    void Update()
    {
        input = ReadMove();
        walking = ReadWalk();

        if (!attacking && ReadAttack() && anims.Has(attackAnimation))
        {
            attacking = true;
            anims.Play(attackAnimation, input.sqrMagnitude > 0.01f ? input : anims.Facing, restart: true);
        }
        if (attacking)
        {
            if (!anims.IsFinished()) return;
            attacking = false;
        }

        bool moving = input.sqrMagnitude > 0.01f;
        if (!moving) anims.Play(idleAnimation, anims.Facing);
        else if (walking && anims.Has(walkAnimation) && anims.Resolve(walkAnimation) != anims.Resolve(moveAnimation))
            anims.Play(walkAnimation, input);
        else anims.Play(moveAnimation, input);
    }

    void FixedUpdate()
    {
        var target = attacking ? Vector2.zero : input * (walking ? walkSpeed : moveSpeed);
        target.y *= verticalSpeedScale;
        velocity = acceleration > 0f
            ? Vector2.SmoothDamp(velocity, target, ref velocityRef, acceleration, Mathf.Infinity, Time.fixedDeltaTime)
            : target;
#if UNITY_6000_0_OR_NEWER
        rb.linearVelocity = velocity;
#else
        rb.velocity = velocity;
#endif
    }

    static Vector2 ReadMove()
    {
        Vector2 v = Vector2.zero;
#if ENABLE_INPUT_SYSTEM
        var k = Keyboard.current;
        if (k != null)
        {
            if (k.aKey.isPressed || k.leftArrowKey.isPressed) v.x -= 1f;
            if (k.dKey.isPressed || k.rightArrowKey.isPressed) v.x += 1f;
            if (k.sKey.isPressed || k.downArrowKey.isPressed) v.y -= 1f;
            if (k.wKey.isPressed || k.upArrowKey.isPressed) v.y += 1f;
        }
        var g = Gamepad.current;
        if (g != null)
        {
            var stick = g.leftStick.ReadValue();
            if (stick.sqrMagnitude > 0.04f) v = stick;
        }
#else
        v = new Vector2(Input.GetAxisRaw("Horizontal"), Input.GetAxisRaw("Vertical"));
#endif
        return v.sqrMagnitude > 1f ? v.normalized : v;
    }

    static bool ReadWalk()
    {
#if ENABLE_INPUT_SYSTEM
        var k = Keyboard.current;
        var g = Gamepad.current;
        return (k != null && k.leftShiftKey.isPressed) || (g != null && g.buttonEast.isPressed);
#else
        return Input.GetKey(KeyCode.LeftShift);
#endif
    }

    static bool ReadAttack()
    {
#if ENABLE_INPUT_SYSTEM
        var k = Keyboard.current;
        var m = Mouse.current;
        var g = Gamepad.current;
        return (k != null && k.jKey.wasPressedThisFrame) || (m != null && m.leftButton.wasPressedThisFrame)
               || (g != null && g.buttonWest.wasPressedThisFrame);
#else
        return Input.GetKeyDown(KeyCode.J) || Input.GetMouseButtonDown(0);
#endif
    }
}
