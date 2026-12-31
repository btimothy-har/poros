//! Makes the Rust types of the API from `api.json`, which `make api` writes from Django. So an engine
//! that does not follow a change of the API does not compile.

use std::{collections::BTreeMap, env, fs, path::Path};

use schemars::schema::{Schema, SchemaObject};
use serde_json::{Map, Value, json};
use typify::{TypeSpace, TypeSpaceImpl, TypeSpaceSettings};

fn main() {
    println!("cargo::rerun-if-changed=api.json");
    let text = fs::read_to_string("api.json").expect("api.json is there");
    let mut description: Value = serde_json::from_str(&text).expect("api.json is JSON");
    // Ninja titles each field, and typify would name a type for it, so that two fields `kind` clash.
    // Without a title it is named for both, as in `PriceReadKind`.
    for (_, schema) in schemas_of(&mut description) {
        for (_, field) in schema["properties"].as_object_mut().into_iter().flatten() {
            field.as_object_mut().map(|field| field.remove("title"));
        }
    }
    let schemas: BTreeMap<String, Schema> =
        serde_json::from_value(description["components"]["schemas"].take())
            .expect("api.json has schemas");

    // core/poros/trading/plans.py gives every price this format.
    let price: SchemaObject =
        serde_json::from_value(json!({"type": "string", "format": "decimal"}))
            .expect("it is a schema");
    let mut settings = TypeSpaceSettings::default();
    settings.with_conversion(
        price,
        "crate::number::Number",
        [TypeSpaceImpl::Display, TypeSpaceImpl::FromStr].into_iter(),
    );

    let mut types = TypeSpace::new(&settings);
    types
        .add_ref_types(schemas)
        .expect("typify knows every schema");
    let tokens = types.to_stream().expect("typify writes the types");
    let file = syn::parse2(tokens).expect("the types are Rust");
    let folder = env::var("OUT_DIR").expect("cargo names a folder");
    fs::write(
        Path::new(&folder).join("api.rs"),
        prettyplease::unparse(&file),
    )
    .expect("the types can be written");
}

fn schemas_of(description: &mut Value) -> &mut Map<String, Value> {
    description["components"]["schemas"]
        .as_object_mut()
        .expect("api.json has schemas")
}
