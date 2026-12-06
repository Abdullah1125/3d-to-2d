using BoneToPix;
using UnityEngine;
#if ENABLE_INPUT_SYSTEM
using UnityEngine.InputSystem;
#endif

/// <summary>
/// Side-view platformer movement for a BoneToPix character.
///   A/D or arrows (or gamepad stick) : run      Space / W / Up / gamepad South : jump
///   J / left mouse / gamepad West    : attack (if an attack clip exists)
/// Animations are picked automatically by BoneToPixAnimator: idle, move (run/walk),
/// jump and fall when airborne (if baked), attack; facing left mirrors the right-facing art.
/// </summary>
[RequireComponent(typeof(Rigidbody2D))]
public class PlayerController2D : MonoBehaviour
{
    [Header("Movement")]
    public float runSpeed = 5f;
    public float jumpSpeed = 8f;
    [Tooltip("Can the character steer while attacking on the ground?")]
    public bool moveWhileAttacking = false;

    [Header("Animations (name or category: idle, move, jump, fall, attack)")]
    public string idleAnimation = "idle";
    public string moveAnimation = "move";
    public string jumpAnimation = "jump";
    public string fallAnimation = "fall";
    public string attackAnimation = "attack";

    Rigidbody2D rb;
    BoneToPixAnimator anims;
    ContactFilter2D groundFilter;
    float moveInput;
    bool jumpPressed, attacking;
    Vector2 facing = Vector2.right;

    void Awake()
    {
        rb = GetComponent<Rigidbody2D>();
        anims = GetComponent<BoneToPixAnimator>();
        if (anims == null) anims = gameObject.AddComponent<BoneToPixAnimator>();
        groundFilter = new ContactFilter2D();
        groundFilter.SetNormalAngle(45f, 135f); // only contacts whose normal points up = floor
        groundFilter.useTriggers = false;
    }

    void Update()
    {
        moveInput = ReadMove();
        if (ReadJump()) jumpPressed = true;
        if (Mathf.Abs(moveInput) > 0.1f) facing = new Vector2(Mathf.Sign(moveInput), 0f);

        if (!attacking && ReadAttack() && anims.Has(attackAnimation))
        {
            attacking = true;
            anims.Play(attackAnimation, facing, restart: true);
        }
        if (attacking)
        {
            if (!anims.IsFinished()) return;
            attacking = false;
        }

        bool grounded = IsGrounded;
        float vy = Velocity.y;
        if (!grounded && vy > 0.1f && anims.Has(jumpAnimation)) anims.Play(jumpAnimation, facing);
        else if (!grounded && vy < -0.1f && anims.Has(fallAnimation)) anims.Play(fallAnimation, facing);
        else if (Mathf.Abs(moveInput) > 0.1f) anims.Play(moveAnimation, facing);
        else anims.Play(idleAnimation, facing);
    }

    void FixedUpdate()
    {
        var v = Velocity;
        bool locked = attacking && !moveWhileAttacking && IsGrounded;
        v.x = locked ? 0f : moveInput * runSpeed;
        if (jumpPressed && IsGrounded && !attacking) v.y = jumpSpeed;
        jumpPressed = false;
        Velocity = v;
    }

    public bool IsGrounded => rb.IsTouching(groundFilter);

    Vector2 Velocity
    {
#if UNITY_6000_0_OR_NEWER
        get => rb.linearVelocity;
        set => rb.linearVelocity = value;
#else
        get => rb.velocity;
        set => rb.velocity = value;
#endif
    }

    static float ReadMove()
    {
        float x = 0f;
#if ENABLE_INPUT_SYSTEM
        var k = Keyboard.current;
        if (k != null)
        {
            if (k.aKey.isPressed || k.leftArrowKey.isPressed) x -= 1f;
            if (k.dKey.isPressed || k.rightArrowKey.isPressed) x += 1f;
        }
        var g = Gamepad.current;
        if (g != null && Mathf.Abs(g.leftStick.ReadValue().x) > 0.2f) x = g.leftStick.ReadValue().x;
#else
        x = Input.GetAxisRaw("Horizontal");
#endif
        return Mathf.Clamp(x, -1f, 1f);
    }

    static bool ReadJump()
    {
#if ENABLE_INPUT_SYSTEM
        var k = Keyboard.current;
        var g = Gamepad.current;
        return (k != null && (k.spaceKey.wasPressedThisFrame || k.wKey.wasPressedThisFrame || k.upArrowKey.wasPressedThisFrame))
               || (g != null && g.buttonSouth.wasPressedThisFrame);
#else
        return Input.GetButtonDown("Jump");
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
