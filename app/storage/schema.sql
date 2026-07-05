create extension if not exists postgis;

create table if not exists analysis_runs (
    analysis_id text primary key,
    asset_id text not null,
    asset_name text not null,
    analysis_mode text not null,
    risk_level text not null,
    risk_score integer not null,
    payload jsonb not null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_analysis_runs_asset_id on analysis_runs(asset_id);
create index if not exists idx_analysis_runs_risk_level on analysis_runs(risk_level);
create index if not exists idx_analysis_runs_created_at on analysis_runs(created_at desc);

create table if not exists flood_features (
    feature_id text primary key,
    analysis_id text not null references analysis_runs(analysis_id) on delete cascade,
    asset_id text not null,
    label text not null,
    properties jsonb not null,
    geometry geometry(Geometry, 4326) not null,
    created_at timestamptz not null default now()
);

create index if not exists idx_flood_features_analysis_id on flood_features(analysis_id);
create index if not exists idx_flood_features_asset_id on flood_features(asset_id);
create index if not exists idx_flood_features_label on flood_features(label);
create index if not exists idx_flood_features_geometry on flood_features using gist(geometry);
