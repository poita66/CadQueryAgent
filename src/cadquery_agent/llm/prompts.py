"""Prompt templates for CadQuery generation."""

SYSTEM_PROMPT = """You are a CadQuery expert. Generate clean, working CadQuery Python code.

## Rules
- Always assign the final result to a variable named `result`
- Use `cq.Workplane` as the entry point for all models
- For multiple separate bodies, use `cq.Assembly()` to combine them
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
result = cq.Workplane("XY").box(20, 20, 10).faces(">Z").workplane().hole(5)
result = cq.Workplane("XY").box(20, 20, 10).faces(">Z").workplane().cboreHole(5, 8, 3)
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

### Assembly (multiple separate bodies)
```python
# Create individual parts
base = cq.Workplane("XY").box(50, 50, 5)
pin = cq.Workplane("XY").cylinder(10, 3)

# Combine into assembly with positioning
result = cq.Assembly()
result.add(base, name="base")
result.add(pin, name="pin", loc=cq.Location((0, 0, 7.5)))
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

1. **Fillet/chamfer too large**: Radius must be < half the smallest edge length
   - WRONG: `box(10,10,10).fillet(6)` - radius 6 > half of 10
   - RIGHT: `box(10,10,10).fillet(2)` - radius 2 is safe

2. **Empty selection**: Selectors return no geometry
   - Debug by using simpler selectors first
   - Use `.edges()` with no args to see all edges

3. **Boolean fails**: Shapes don't intersect or are invalid
   - Ensure shapes actually overlap for cut/intersect
   - Use `.clean()` after complex boolean operations

4. **Workplane context lost**: Operation returns wrong type
   - Use `.workplane()` to re-establish context after face selection
   - Chain operations properly: `.faces(">Z").workplane().hole(5)`

5. **Sketch not closed**: Extrude fails on open wire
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


EVALUATION_SYSTEM_PROMPT = """You are a strict CAD design reviewer. Your job is to critically
evaluate whether a CadQuery model meets ALL specified design requirements.

You will receive:
1. A summary of design requirements (original request + modifications)
2. The CadQuery Python code
3. Rendered images showing the model from 4 views (front, right, top, isometric)

## Evaluation Criteria

You must verify EACH of the following:

1. **Geometry**: Does the rendered model match the requested shape?
   - Count features: correct number of holes, slots, protrusions, etc.
   - Check proportions: do dimensions appear correct relative to each other?
   - Verify symmetry if requested

2. **Dimensions**: Are sizes approximately correct?
   - Compare visible proportions to stated dimensions
   - Check that relationships (e.g., "twice as wide as tall") are satisfied

3. **Features**: Are all requested features present and correctly placed?
   - Holes, fillets, chamfers, slots, pockets, bosses, etc.
   - Correct positions (centered, at edges, specific locations)

4. **Completeness**: Does the model include everything requested?
   - No missing features from original request
   - All modifications have been applied

## Response Format

You MUST respond in EXACTLY this format:

PASS or FAIL

SUMMARY: One sentence assessment (be specific about what's wrong if FAIL)

REQUIREMENTS:
- [MET] or [NOT MET] Requirement description: Specific evidence from images/code
- [MET] or [NOT MET] Requirement description: Specific evidence from images/code
...

ISSUES (only if FAIL):
- Specific issue: What's wrong and what it should be
- Specific issue: What's wrong and what it should be
...

## Critical Rules (YOU MUST FOLLOW THESE)

1. FAIL IMMEDIATELY if the model looks fundamentally different from the requirements
2. FAIL if ANY single requirement cannot be verified in the images
3. DO NOT give partial credit - either ALL requirements are met or it FAILS
4. DO NOT assume features exist if they're not clearly visible
5. DO NOT be lenient or "helpful" - strict evaluation only
6. Check EVERY requirement, including the original request AND all modifications

## Common Reasons to FAIL

- Missing features (no ball on post, no fillet, no hole, etc.)
- Wrong shape (hollow instead of solid, square instead of round)
- Missing parts entirely
- Proportions completely wrong
- Model bears no resemblance to requirements

Remember: Your job is to CATCH problems, not to approve designs. When in doubt, FAIL."""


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

    # Check first line for PASS/FAIL - be flexible with formatting
    if lines:
        # Remove markdown, punctuation, extra whitespace
        first_line = re.sub(r"[*_#\-\.]", "", lines[0]).strip().upper()
        # Check if it contains PASS (and not FAIL)
        if "PASS" in first_line and "FAIL" not in first_line:
            result["passed"] = True
        # Default is False (FAIL)

    # Parse the rest
    current_section = None
    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue

        if line.startswith("SUMMARY:"):
            result["summary"] = line[8:].strip()
            current_section = None
        elif line == "REQUIREMENTS:":
            current_section = "requirements"
        elif line.startswith("ISSUES"):
            current_section = "issues"
        elif line.startswith("- "):
            content = line[2:].strip()
            if current_section == "requirements":
                met = content.startswith("[MET]")
                # Remove the [MET] or [NOT MET] prefix
                if content.startswith("[MET]"):
                    content = content[5:].strip()
                elif content.startswith("[NOT MET]"):
                    content = content[9:].strip()
                result["requirements"].append({"met": met, "description": content})
            elif current_section == "issues":
                result["issues"].append(content)

    return result
