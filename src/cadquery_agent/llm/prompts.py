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

Generate the updated CadQuery code incorporating the requested changes. Assign the final result to `result`."""


def build_error_fix_prompt(
    original_request: str,
    failed_code: str,
    error_message: str,
) -> str:
    """Build the prompt to fix code that produced an error."""
    return f"""## Original Design Request
{original_request}

## Code That Failed
```python
{failed_code}
```

## Error Message
{error_message}

Fix the code to resolve this error. Assign the final result to `result`."""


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


EVALUATION_SYSTEM_PROMPT = """You are a CAD design reviewer. Your job is to evaluate whether a CadQuery model meets the specified design requirements.

You will be given:
1. A summary of all user requirements
2. The current CadQuery code
3. Rendered images of the model from multiple views

Your task is to determine if the model satisfies ALL requirements and identify any issues.

## Response Format
You MUST respond in exactly this format:

PASS or FAIL

SUMMARY: One sentence overall assessment

REQUIREMENTS:
- [MET/NOT MET] Requirement 1: Brief explanation
- [MET/NOT MET] Requirement 2: Brief explanation
...

ISSUES (if FAIL):
- Issue 1: What needs to be fixed
- Issue 2: What needs to be fixed
...

Be strict but fair. Minor cosmetic differences are acceptable if the functional requirements are met."""


def build_evaluation_prompt(
    requirements_summary: str,
    current_code: str,
) -> str:
    """Build the prompt for evaluating the design against requirements."""
    return f"""## Design Requirements Summary
{requirements_summary}

## Current CadQuery Code
```python
{current_code}
```

## Rendered Views
The images show the current model from multiple angles:
- Front view (looking at XY plane from -Y)
- Right view (looking at YZ plane from +X)
- Top view (looking at XZ plane from +Z)
- Isometric view (from +X, -Y, +Z direction)

Evaluate whether this model meets ALL the specified requirements. Be thorough but fair."""


def build_requirements_summary(
    original_request: str,
    modification_requests: list[str],
) -> str:
    """
    Build a summary of all user requirements for evaluation.

    Combines the original request with all modification requests
    to create a comprehensive requirements list.
    """
    parts = [f"Original request: {original_request}"]

    if modification_requests:
        parts.append("\nSubsequent modifications:")
        for i, req in enumerate(modification_requests, 1):
            parts.append(f"{i}. {req}")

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

Fix the identified issues while maintaining all existing functionality that passed evaluation. Generate the corrected CadQuery code."""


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
    response = response.strip()
    lines = response.split("\n")

    result = {
        "passed": False,
        "summary": "",
        "requirements": [],
        "issues": [],
        "raw": response,
    }

    # Check first line for PASS/FAIL
    if lines:
        first_line = lines[0].strip().upper()
        result["passed"] = first_line == "PASS"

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
