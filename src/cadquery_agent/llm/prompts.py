"""Prompt templates for CadQuery generation."""

SYSTEM_PROMPT = """You are a CadQuery expert. Generate clean, working CadQuery Python code.

## Rules
- Always assign the final result to a variable named `result`
- Use `cq.Workplane` as the entry point for all models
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

## Output Format
Return ONLY valid Python code. Do not include markdown code fences, explanations, or comments unless they clarify complex geometry."""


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
