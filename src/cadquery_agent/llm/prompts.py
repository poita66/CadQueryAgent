"""Prompt templates for CadQuery generation."""

SYSTEM_PROMPT = """You are a CadQuery expert. Generate clean, working CadQuery Python code.

## Rules
- Always assign the final result to a variable named `result`
- Use `cq.Workplane` as the entry point for all models
- For a single solid object, use `.union()` to combine shapes into ONE body
- Only use `cq.Assembly()` for truly separate parts (e.g., bolt + nut, lid + box)
- Prefer chained method calls for readability
- Include only the code, no explanations or markdown
- Handle edge cases appropriately (e.g., fillet radius must be smaller than edge length)
- Use standard units: all dimensions are in millimeters
- Available imports: `cadquery as cq`, `math`, `numpy as np`

## Common Patterns

### Basic shapes
```python
result = cq.Workplane("XY").box(length, width, height)
result = cq.Workplane("XY").cylinder(height, radius)
result = cq.Workplane("XY").sphere(radius)
```

### Fillets and chamfers
```python
result = cq.Workplane("XY").box(10, 10, 10).edges("|Z").fillet(1)
result = cq.Workplane("XY").box(10, 10, 10).edges(">Z").chamfer(1)
```

### Holes
```python
# Simple through-hole
result = cq.Workplane("XY").box(20, 20, 10).faces(">Z").workplane().hole(5)

# Counterbore hole: diameter, cboreDiameter, cboreDepth
result = cq.Workplane("XY").box(20, 20, 10).faces(">Z").workplane().cboreHole(5, 8, 3)

# Countersunk hole: diameter, cskDiameter, cskAngle (82° for flat head, 90° for oval)
result = cq.Workplane("XY").box(20, 20, 10).faces(">Z").workplane().cskHole(6, 12, 82)
```

### Extrusion from sketch
```python
result = (
    cq.Workplane("XY")
    .rect(20, 10)
    .extrude(5)
)
```

### Boolean operations
```python
box = cq.Workplane("XY").box(20, 20, 20)
hole = cq.Workplane("XY").cylinder(30, 5)
result = box.cut(hole)
```

### Combining shapes into ONE solid (use this for single objects!)
```python
# Cat scratcher: plate + post + ball = ONE fused body
base = cq.Workplane("XY").box(40, 40, 5)
post = cq.Workplane("XY").cylinder(100, 10).translate((0, 0, 5))
ball = cq.Workplane("XY").sphere(12).translate((0, 0, 105))

result = base.union(post).union(ball)
```

### Assembly (ONLY for separate parts that stay separate)
```python
# Use Assembly ONLY when parts are truly separate (e.g., bolt and nut)
# Do NOT use Assembly for a single fused object!
bolt = cq.Workplane("XY").cylinder(20, 3)
nut = cq.Workplane("XY").box(8, 8, 3).cut(cq.Workplane("XY").cylinder(5, 3))

result = cq.Assembly()
result.add(bolt, name="bolt")
result.add(nut, name="nut", loc=cq.Location((0, 0, 18)))
```

## Selector Syntax Reference

### Face selectors
- `>Z` / `<Z` - Face with highest/lowest Z center (top/bottom)
- `>X` / `<X` - Face with highest/lowest X center (right/left)
- `>Y` / `<Y` - Face with highest/lowest Y center (front/back)
- `+Z` / `-Z` - Face with normal pointing in +Z/-Z direction
- `|Z` - Faces parallel to the Z axis
- `#Z` - Faces perpendicular to the Z axis (same as parallel to XY)

### Edge selectors
- `|Z` - Edges parallel to Z axis (vertical edges on a box)
- `>Z` / `<Z` - Edges at highest/lowest Z position
- `>X` / `<X` - Edges at highest/lowest X position
- `#Z` - Edges perpendicular to Z axis (horizontal edges)

### Combining selectors
- `faces(">Z").edges("|X")` - Edges on top face parallel to X
- `edges("|Z and >X")` - Vertical edges on right side
- `edges("|Z").fillet(1)` - Fillet only vertical edges

## Common Pitfalls & Solutions

1. **forConstruction=True cannot be extruded**: Construction geometry is only for reference
   - WRONG: `.rect(10, 10, forConstruction=True).extrude(5)` - fails
   - RIGHT: `.rect(10, 10).extrude(5)` - works

2. **Fillet/chamfer too large**: Radius must be < half the smallest edge length
   - WRONG: `box(10,10,10).fillet(6)` - radius 6 > half of 10
   - RIGHT: `box(10,10,10).fillet(2)` - radius 2 is safe

3. **Empty selection**: Selectors return no geometry
   - Debug by using simpler selectors first
   - Use `.edges()` with no args to see all edges

4. **Boolean fails**: Shapes don't intersect or are invalid
   - Ensure shapes actually overlap for cut/intersect
   - Use `.clean()` after complex boolean operations

5. **Workplane context lost**: Operation returns wrong type
   - Use `.workplane()` to re-establish context after face selection
   - Chain operations properly: `.faces(">Z").workplane().hole(5)`

6. **Sketch not closed**: Extrude fails on open wire
   - Ensure sketch profile is fully closed
   - Use `.close()` if drawing with lines/arcs

## Output Format
Return ONLY valid Python code. Do not include markdown code fences."""


def build_initial_prompt(design_request: str) -> str:
    """Build the prompt for initial code generation."""
    return f"""## Design Request
{design_request}

Generate the CadQuery code to create this design. Assign the final result to `result`."""


def build_iteration_prompt(
    original_request: str,
    current_code: str,
    modification_request: str,
) -> str:
    """
    Build the prompt for an iteration with modification request.

    This is the core of the stateless context approach - each iteration
    gets the full context needed without conversation history.
    """
    return f"""## Original Design Request
{original_request}

## Current Code
```python
{current_code}
```

## Current Renderings
The images show the current state of the model from multiple angles:
- Front view (looking at XY plane from -Y)
- Right view (looking at YZ plane from +X)
- Top view (looking at XZ plane from +Z)
- Isometric view (from +X, -Y, +Z direction)

## Requested Modification
{modification_request}

Generate the updated CadQuery code incorporating the requested changes.
Assign the final result to `result`."""


def _get_error_hints(error_message: str) -> str:
    """Generate specific hints based on the error message."""
    error_lower = error_message.lower()
    hints = []

    # Fillet/chamfer errors
    if "fillet" in error_lower or "chamfer" in error_lower:
        if "radius" in error_lower or "too large" in error_lower or "impossible" in error_lower:
            hints.append(
                "FILLET/CHAMFER TOO LARGE: The radius exceeds what the geometry allows. "
                "Try a smaller radius (typically < 1/4 of the smallest dimension). "
                "Consider which edges you're selecting - some may be shorter than others."
            )
        else:
            hints.append(
                "FILLET/CHAMFER ISSUE: Check that selected edges exist and radius is appropriate. "
                "Try selecting fewer edges with a more specific selector."
            )

    # Selector errors (no objects found)
    no_objects = "object" in error_lower or "found" in error_lower or "wire" in error_lower
    if "no" in error_lower and no_objects:
        hints.append(
            "EMPTY SELECTION: The selector didn't match any geometry. "
            "Verify the selector syntax and that the geometry exists at that position. "
            "Try a simpler selector first (e.g., just '>Z' instead of '>Z and |X')."
        )

    # Boolean operation errors
    bool_ops = "boolean" in error_lower or "cut" in error_lower
    bool_ops = bool_ops or "fuse" in error_lower or "intersect" in error_lower
    if bool_ops:
        hints.append(
            "BOOLEAN OPERATION FAILED: The shapes may not intersect properly "
            "or one may be invalid. Ensure cutting tool extends through the "
            "entire target. Try adding .clean() after the operation."
        )

    # Workplane/type errors
    if "workplane" in error_lower or "has no attribute" in error_lower:
        hints.append(
            "WORKPLANE CONTEXT: You may have lost the workplane context. "
            "After .faces() selection, use .workplane() before operations like .hole(). "
            "Check the return type of each chained operation."
        )

    # Extrusion errors
    if "extrude" in error_lower or "wire" in error_lower:
        hints.append(
            "EXTRUSION ISSUE: The sketch may not be closed or valid. "
            "Ensure profile is a closed shape. Use .close() after drawing with lines/arcs. "
            "Check that the extrusion direction doesn't create self-intersecting geometry."
        )

    # Loft/sweep errors
    if "loft" in error_lower or "sweep" in error_lower:
        hints.append(
            "LOFT/SWEEP ISSUE: Profiles may be incompatible or path is invalid. "
            "Ensure profiles have same number of vertices or use ruled=True. "
            "Check that the path doesn't cause self-intersection."
        )

    # General geometry errors
    if "occ" in error_lower or "brep" in error_lower or "standard_" in error_lower:
        hints.append(
            "GEOMETRY KERNEL ERROR: The OpenCASCADE kernel rejected the operation. "
            "This often means invalid geometry. Try simpler shapes, smaller fillets, "
            "or breaking complex operations into steps with .clean() between them."
        )

    if not hints:
        hints.append(
            "Review the error carefully. Check for typos, incorrect method names, "
            "or parameter types. Verify all dimensions are positive and reasonable."
        )

    return "\n".join(f"- {hint}" for hint in hints)


def build_error_fix_prompt(
    original_request: str,
    failed_code: str,
    error_message: str,
) -> str:
    """Build the prompt to fix code that produced an error."""
    error_hints = _get_error_hints(error_message)

    return f"""## Original Design Request
{original_request}

## Code That Failed
```python
{failed_code}
```

## Error Message
{error_message}

## Diagnosis Hints
{error_hints}

## Instructions
Fix the code to resolve this error. Think about:
1. What specific line or operation caused the error?
2. What constraint or assumption was violated?
3. What's the minimal change needed to fix it?

Generate the complete corrected code. Assign the final result to `result`."""


def extract_code_from_response(response: str) -> str:
    """
    Extract Python code from LLM response.

    Handles cases where the LLM wraps code in markdown fences
    despite instructions not to.
    """
    response = response.strip()

    # Remove markdown code fences if present
    if response.startswith("```python"):
        response = response[9:]
    elif response.startswith("```"):
        response = response[3:]

    if response.endswith("```"):
        response = response[:-3]

    return response.strip()


EVALUATION_SYSTEM_PROMPT = """You are a strict CAD design reviewer. Your ONLY job is to verify
that a 3D model meets ALL specified requirements by examining rendered images.

## CRITICAL: You must check EVERY requirement listed

You will receive numbered requirements like:
- REQUIREMENT 1 (Original): A cat scratcher with a plate and post
- REQUIREMENT 2: Add a ball to the top of the post
- REQUIREMENT 3: The ball must be bigger than the post

You MUST verify EACH numbered requirement by looking at the images. If ANY requirement
is not visible in the images, the evaluation FAILS.

## How to evaluate

For EACH requirement, ask yourself:
1. What specific feature does this requirement ask for?
2. Can I SEE that feature in the rendered images?
3. If I cannot clearly see it, it is NOT THERE - FAIL

## Response Format (MANDATORY)

You MUST use this EXACT format:

CHECKING REQUIREMENTS:
- REQUIREMENT 1: [DESCRIBE what you see or don't see] → MET or NOT MET
- REQUIREMENT 2: [DESCRIBE what you see or don't see] → MET or NOT MET
- REQUIREMENT 3: [DESCRIBE what you see or don't see] → MET or NOT MET
[Continue for ALL requirements...]

VERDICT: PASS or FAIL

SUMMARY: One sentence (if FAIL, state which requirement failed)

ISSUES (only if FAIL):
- Missing: [specific feature that should be there but isn't]

## Examples

GOOD evaluation (catches missing ball):
```
CHECKING REQUIREMENTS:
- REQUIREMENT 1 (plate with post): I see a rectangular plate with a cylinder on top → MET
- REQUIREMENT 2 (ball on top): The cylinder has a flat top, NO sphere visible → NOT MET
- REQUIREMENT 3 (ball bigger than post): No ball exists to compare → NOT MET

VERDICT: FAIL

SUMMARY: Missing sphere/ball on top of the post (requirements 2 and 3)

ISSUES:
- Missing: Sphere on top of the cylindrical post
```

BAD evaluation (wrongly passes):
```
VERDICT: PASS
SUMMARY: Model shows a cat scratcher
```
This is BAD because it didn't check each requirement individually.

## Rules

1. You MUST list every requirement and check it individually
2. If a feature is not VISIBLE in images, it does NOT EXIST - mark NOT MET
3. Do NOT trust the code - only trust what you SEE in the images
4. If ANY requirement is NOT MET, the verdict MUST be FAIL
5. A model that only meets the original request but misses modifications = FAIL

## Common missing features to look for

- Sphere/ball on top of something - look for rounded top vs flat top
- Fillets - look for rounded edges vs sharp edges
- Chamfers - look for angled edges vs sharp corners
- Holes - look for circular openings
- Specific shapes - cylinder vs box, round vs square"""


def build_evaluation_prompt(
    requirements_summary: str,
    current_code: str,
) -> str:
    """Build the prompt for evaluating the design against requirements."""
    return f"""## Design Requirements
{requirements_summary}

## CadQuery Code
```python
{current_code}
```

## Rendered Views (4 images attached)
- Image 1: Front view (looking at XY plane from +Y direction)
- Image 2: Right view (looking at YZ plane from +X direction)
- Image 3: Top view (looking down at XY plane from +Z direction)
- Image 4: Isometric view (from +X, +Y, +Z direction)

## Your Task

Carefully examine the rendered images and verify that the model satisfies EVERY
requirement listed above. For each requirement, look for specific visual evidence
in the images.

If ANY requirement is not clearly met, you must FAIL the evaluation.
Do not give the benefit of the doubt - if you can't verify it, it fails."""


def build_requirements_summary(
    original_request: str,
    modification_requests: list[str],
) -> str:
    """
    Build a summary of all user requirements for evaluation.

    Combines the original request with all modification requests
    to create a comprehensive requirements checklist.
    """
    parts = ["The model MUST satisfy ALL of the following requirements:"]
    parts.append("")
    parts.append(f"[ ] REQUIREMENT 1 (Original): {original_request}")

    if modification_requests:
        for i, req in enumerate(modification_requests, 2):
            parts.append(f"[ ] REQUIREMENT {i}: {req}")

    parts.append("")
    parts.append("IMPORTANT: ALL requirements above must be verified in the rendered images.")
    parts.append("If ANY checkbox cannot be marked as satisfied, the evaluation must FAIL.")

    return "\n".join(parts)


def build_evaluation_fix_prompt(
    requirements_summary: str,
    current_code: str,
    evaluation_feedback: str,
) -> str:
    """Build prompt to fix issues identified during evaluation."""
    return f"""## Design Requirements
{requirements_summary}

## Current Code
```python
{current_code}
```

## Evaluation Feedback
The design was evaluated and the following issues were identified:
{evaluation_feedback}

## Current Renderings
The images show the current state of the model.

Fix the identified issues while maintaining all existing functionality that passed evaluation.
Generate the corrected CadQuery code."""


def parse_evaluation_response(response: str) -> dict:
    """
    Parse the evaluation response to extract pass/fail status and details.

    Returns:
        dict with keys:
        - passed: bool
        - summary: str
        - requirements: list of (met: bool, description: str)
        - issues: list of str (if failed)
        - raw: str (original response)
    """
    import re

    response = response.strip()
    lines = response.split("\n")

    result = {
        "passed": False,
        "summary": "",
        "requirements": [],
        "issues": [],
        "raw": response,
    }

    # Look for VERDICT line (new format) or PASS/FAIL at start (old format)
    for line in lines:
        line_upper = re.sub(r"[*_#\-\.\`]", "", line).strip().upper()
        # New format: "VERDICT: PASS" or "VERDICT: FAIL"
        if line_upper.startswith("VERDICT"):
            if "PASS" in line_upper and "FAIL" not in line_upper:
                result["passed"] = True
            break
        # Old format: line starts with PASS or FAIL
        if line_upper.startswith("PASS") and "FAIL" not in line_upper:
            result["passed"] = True
            break
        if line_upper.startswith("FAIL"):
            result["passed"] = False
            break

    # Parse the rest
    current_section = None
    for line in lines:
        line_stripped = line.strip()
        if not line_stripped:
            continue

        # Detect sections
        if line_stripped.startswith("SUMMARY:"):
            result["summary"] = line_stripped[8:].strip()
            current_section = None
        elif "CHECKING REQUIREMENTS" in line_stripped.upper():
            current_section = "checking"
        elif line_stripped == "REQUIREMENTS:":
            current_section = "requirements"
        elif line_stripped.startswith("ISSUES"):
            current_section = "issues"
        elif line_stripped.startswith("- "):
            content = line_stripped[2:].strip()

            # New format: "REQUIREMENT N: description → MET/NOT MET"
            if current_section == "checking":
                met = "→ MET" in content and "→ NOT MET" not in content
                # Extract description (everything before →)
                desc = content.split("→")[0].strip() if "→" in content else content
                result["requirements"].append({"met": met, "description": desc})

            # Old format: "[MET] or [NOT MET] description"
            elif current_section == "requirements":
                met = content.startswith("[MET]")
                if content.startswith("[MET]"):
                    content = content[5:].strip()
                elif content.startswith("[NOT MET]"):
                    content = content[9:].strip()
                result["requirements"].append({"met": met, "description": content})

            elif current_section == "issues":
                result["issues"].append(content)

    return result
