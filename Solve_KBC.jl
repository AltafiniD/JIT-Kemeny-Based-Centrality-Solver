using Pkg
Pkg.activate(@__DIR__)

using CSV
using DataFrames
using JSON3
using Dates

# Helper: emit a tagged log line to stdout immediately (real-time streaming to Python)
function jlog(tag::String, msg::String)
    println(stdout, "$(tag) ▶ $(msg)")
    flush(stdout)
end

# Include core library modules
include(joinpath(@__DIR__, "src", "KemenySolver.jl"))
using .KemenySolver

function print_usage()
    println("""
    Kemeny-Based Centrality (KBC) Standalone Julia Solver
    
    Usage:
      julia --project Solve_KBC.jl <input_file> <output_file> [options]
      
    Arguments:
      input_file          Path to input .csv or .geojson file
      output_file         Path to save computed KBC results (as .csv or .geojson)
      
    Options:
      --reduction         Enable degree-2 vertex reduction (Compressed Graph Mode)
      --no-reduction      Solve Kemeny centrality directly on the uncontracted graph
    """)
end

function parse_args(args)
    if length(args) < 2
        print_usage()
        exit(1)
    end
    
    input_file = args[1]
    output_file = args[2]
    
    use_reduction = false
    reg_val = 1e-8
    
    i = 3
    while i <= length(args)
        if args[i] == "--no-reduction"
            use_reduction = false
        elseif args[i] == "--reduction"
            use_reduction = true
        elseif args[i] == "--reg" && i < length(args)
            reg_val = parse(Float64, args[i+1])
            i += 1
        else
            println(stdout, "Warning: Unknown option: $(args[i])")
            flush(stdout)
        end
        i += 1
    end
    
    return input_file, output_file, use_reduction, reg_val
end

function load_geojson(path::String)::DataFrame
    jlog("Ingestion", "Parsing GeoJSON natively using JSON3: $path")
    geojson_str = read(path, String)
    geojson = JSON3.read(geojson_str)
    
    features = get(geojson, :features, nothing)
    if features === nothing
        error("Invalid GeoJSON: features key not found.")
    end
    
    rows = Dict{Symbol, Any}[]
    for (idx, feat) in enumerate(features)
        geom = get(feat, :geometry, nothing)
        props = get(feat, :properties, nothing)
        
        if geom === nothing || geom.type != "LineString"
            continue
        end
        
        coords = geom.coordinates
        if length(coords) < 2
            continue
        end
        
        p1 = coords[1]
        p2 = coords[end]
        
        row = Dict{Symbol, Any}(
            :seg_id => idx,
            :x1 => Float64(p1[1]),
            :y1 => Float64(p1[2]),
            :z1 => length(p1) >= 3 ? Float64(p1[3]) : 0.0,
            :x2 => Float64(p2[1]),
            :y2 => Float64(p2[2]),
            :z2 => length(p2) >= 3 ? Float64(p2[3]) : 0.0
        )
        
        # Merge properties into row attributes
        if props !== nothing
            for (k, v) in props
                # Preserve standard columns, skip duplicates
                k_sym = Symbol(k)
                if k_sym ∉ (:seg_id, :x1, :y1, :z1, :x2, :y2, :z2)
                    row[k_sym] = v
                end
            end
        end
        
        push!(rows, row)
    end
    
    df = DataFrame(rows)
    jlog("Ingestion", "Parsed $(nrow(df)) LineString features from GeoJSON.")
    return df
end

function save_geojson(df::DataFrame, original_geojson_path::String, output_path::String)
    jlog("Export", "Writing results back to GeoJSON: $output_path")
    geojson_str = read(original_geojson_path, String)
    geojson = JSON3.read(geojson_str)
    
    features = geojson.features
    # Build a lookup dictionary of seg_id -> metrics
    metrics_lookup = Dict{Int, Tuple{Float64, Float64}}()
    for row in eachrow(df)
        metrics_lookup[row.seg_id] = (row.KBC, row.KBC_log)
    end
    
    # We mutate the properties of features in-place (JSON3 objects are read-only, so we compile a new JSON structure)
    new_features = []
    for (idx, feat) in enumerate(features)
        geom = feat.geometry
        props = Dict(Symbol(k) => v for (k, v) in feat.properties)
        
        if haskey(metrics_lookup, idx)
            filt, filt_log = metrics_lookup[idx]
            props[:KBC] = filt
            props[:KBC_log] = filt_log
        else
            props[:KBC] = 0.0
            props[:KBC_log] = 0.0
        end
        
        push!(new_features, Dict(
            :type => "Feature",
            :geometry => geom,
            :properties => props
        ))
    end
    
    new_geojson = Dict(
        :type => "FeatureCollection",
        :features => new_features
    )
    
    open(output_path, "w") do io
        JSON3.write(io, new_geojson)
    end
    jlog("Export", "Wrote $(length(new_features)) features to GeoJSON.")
end

function main()
    input_file, output_file, use_reduction, reg_val = parse_args(ARGS)
    
    start_time = now()
    start_str = Dates.format(start_time, "HH:mm:ss")
    jlog("KBC Solver", "Starting analysis pipeline at $start_str")
    jlog("KBC Solver", "Regularization factor: reg = $reg_val | Graph mode: $(use_reduction ? "Compressed (degree-2 reduction)" : "Uncompressed (no reduction)")")
    
    # Ingestion phase
    df = if endswith(input_file, ".geojson")
        load_geojson(input_file)
    elseif endswith(input_file, ".csv")
        jlog("Ingestion", "Loading CSV: $input_file")
        CSV.read(input_file, DataFrame)
    else
        error("Unsupported input file format. Only .csv and .geojson are supported in pure-Julia.")
    end
    
    jlog("Ingestion", "Dataset loaded. $(nrow(df)) features.")
    
    # Standardize/Clean fields
    if !("seg_id" in names(df))
        df[!, :seg_id] = collect(1:nrow(df))
    end
    
    # Coordinate-independent length computation
    if !("length" in names(df))
        jlog("Preparation", "Computing lengths adaptively (coordinate-independent)...")
        lengths = Float64[]
        z1_col = "z1" in names(df) ? df.z1 : zeros(Float64, nrow(df))
        z2_col = "z2" in names(df) ? df.z2 : zeros(Float64, nrow(df))
        existing_lengths = "shape_length" in names(df) ? df.shape_length : ( "Shape_Length" in names(df) ? df.Shape_Length : nothing )
        
        for i in 1:nrow(df)
            l_exist = existing_lengths !== nothing ? existing_lengths[i] : nothing
            l = compute_segment_length(df.x1[i], df.y1[i], z1_col[i], df.x2[i], df.y2[i], z2_col[i]; existing_length=l_exist)
            push!(lengths, l)
        end
        df[!, :length] = lengths
        jlog("Preparation", "Lengths computed for $(nrow(df)) segments.")
    else
        jlog("Preparation", "Preserving existing 'length' column.")
    end
    
    # Build primal graph — prefer uv-based topology when available
    # (exact OSM junction IDs, no coordinate rounding)
    jlog("Preparation", "Building primal graph...")
    primal_meta = if "node_u_str" in names(df) && "node_v_str" in names(df)
        jlog("Preparation", "uv column detected — using exact junction IDs (bypasses coordinate hashing).")
        build_primal_from_uv(df)
    else
        jlog("Preparation", "No uv column — falling back to coordinate-based junction matching.")
        build_primal_graph(df)
    end
    
    jlog("Preparation", "Primal graph built: $(nrow(primal_meta)) segments.")
    
    # Solve Kemeny centrality
    jlog("Solve", "Running Kemeny sparse linear algebra...")
    results_df = compute_kbc(primal_meta; use_reduction=use_reduction, reg=reg_val)
    
    jlog("Solve", "Kemeny centrality computed for all segments.")
    
    # Export phase
    if endswith(output_file, ".geojson") && endswith(input_file, ".geojson")
        save_geojson(results_df, input_file, output_file)
    else
        jlog("Export", "Writing results to CSV: $output_file")
        df_to_join = df
        for col in ["KBC", "KBC_log"]
            if col in names(df_to_join)
                df_to_join = select(df_to_join, Not(Symbol(col)))
            end
        end
        # Left-join metrics to preserve all original attributes
        out_df = leftjoin(df_to_join, results_df[:, [:seg_id, :KBC, :KBC_log]], on=:seg_id)
        CSV.write(output_file, out_df)
    end
    
    dur = round((now() - start_time).value / 1000.0, digits=2)
    jlog("KBC Solver", "Analysis complete in $(dur)s.")
end

main()
