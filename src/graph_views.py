"""Local desktop pages for authoring knowledge graph packages."""

from html import escape
from urllib.parse import quote

from .form_fields import form_field


def graph_list(contents):
    graph = contents.get("knowledgeGraph", {})
    cards = []
    for key, profile in graph.get("profiles", {}).items():
        label = escape(profile.get("label", key))
        meta = escape(key) + (" · Package default" if graph.get("defaultProfile") == key else "")
        target = quote(key, safe="")
        cards.append(f'<div class="model model-entry"><div><div class="model-title">{label}</div><small>{meta}</small></div>'
                     f'<div class="actions"><a class="ld-button" href="/graphs/design/{target}">Questions and connections</a><a class="ld-button" href="/graphs/resources/{target}">Instructions and rules</a><a class="ld-button" href="/graphs/edit/{target}" aria-label="Edit {label}">Edit</a>'
                     f'<a class="ld-button danger" href="/graphs/remove/{target}" aria-label="Remove {label}">Remove</a></div></div>')
    return "".join(cards) or '<p class="panel-body">No personal knowledge graphs in this package.</p>'


def graph_editor(profiles, default_id, key, revision, *, removing=False, submitted=None):
    profile = profiles.get(key, {})
    hidden = (f'<input type="hidden" name="revision" value="{revision}">'
              f'<input type="hidden" name="profile" value="{escape(key, quote=True)}">')
    if removing:
        title = "Remove graph"
        form = (f'<form class="panel profile-editor" method="post" action="/graphs/remove">{hidden}'
                f'<p>Remove <strong>{escape(profile.get("label", key))}</strong> and its graph-specific editor settings from this package? '
                'Schema, ontology and other resource files stay in the folder.</p>'
                '<footer><button class="ld-button danger">Remove graph</button><a href="/graphs">Cancel</a></footer></form>')
    else:
        context = profile.get("contextFiles", {})
        values = submitted if submitted is not None else dict(
            id=key, label=profile.get("label", ""), description=profile.get("description", ""),
            endpoint=profile.get("sparql", {}).get("endpoint", ""), method=profile.get("sparql", {}).get("method", "POST"),
            schema=context.get("assistantSchema", ""), ontologies="\n".join(context.get("ontologies", [])),
            default=(key == default_id if key else not profiles and not default_id))
        def field(name, label, help_text, **options):
            return form_field(name, label, help_text, value=values.get(name, ""), **options)
        title = "Edit graph" if key else "Add graph"
        basic = (field("label", "Name", "Display name of this knowledge graph.", attrs="required")
                 + field("id", "Profile ID", "Leave blank to use an ID based on the name. The ID stays fixed once saved.",
                       attrs="readonly" if key else 'pattern="[A-Za-z][A-Za-z0-9_\\-]*"')
                 + field("description", "Description", "What does the graph contain?", kind="textarea", wide=True))
        connection = (field("endpoint", "SPARQL endpoint", "Enter the HTTP or HTTPS URL for SPARQL queries.", kind="url", attrs="required")
                      + field("method", "Request method", "Use the method supported by the endpoint.", options={"GET": "GET", "POST": "POST"}))
        schema_fields = (field("schema", "Assistant schema path", "Path to a JSON file already in the package. Alternatively choose a file below.", wide=True)
                     + form_field("schemaFile", "Choose schema file", "Import a JSON file from your computer and use it as the schema.", kind="file", attrs='accept=".json"', wide=True)
                      )
        resources = (field("ontologies", "Ontology paths", "One package-relative path per line, in the order to use. Leave empty for a graph without ontologies.",
                             kind="textarea", attrs='rows="3"', wide=True)
                     + form_field("ontologyFiles", "Add ontology files", "Append files from your computer. After saving you can reorder or remove their paths.",
                                  kind="file", attrs='multiple accept=".ttl,.rdf,.owl"', wide=True))
        default = form_field("default", "Package default graph", "Select the default when installing this package. Another package can supply the default if you clear this box.",
                             kind="checkbox", attrs="checked" if values.get("default") else "")
        form = (f'<form class="panel profile-editor" method="post" action="/graphs/save" enctype="multipart/form-data">'
                f'<input type="hidden" name="revision" value="{revision}"><input type="hidden" name="original" value="{escape(key, quote=True)}">'
                f'<fieldset><legend>Profile</legend><div class="fields">{basic}</div>{default}</fieldset>'
                f'<fieldset><legend>SPARQL</legend><div class="fields">{connection}</div></fieldset>'
                f'<fieldset><legend>Ontologies (optional)</legend><div class="fields">{resources}</div></fieldset>'
                f'<details><summary>Use an existing Assistant schema</summary><div class="fields">{schema_fields}</div></details>'
                '<footer><button class="ld-button" formaction="/graphs/save-test">Save and test connection</button>'
                '<button class="ld-button">Save graph</button><a href="/graphs">Back to graphs</a></footer></form>')
        if key:
            form += (f'<section class="panel profile-editor"><h2>Graph profile</h2>'
                     '<p>Describe classes and connect their fields, or explore the endpoint directly.</p>'
                     f'<a class="ld-button" href="/graphs/design/{quote(key, safe="")}">Questions and connections</a></section>')
    return title, form
