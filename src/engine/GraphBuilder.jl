# -----------------------------------------------------------------------------
# <JIT KBC Solver: Julia Engine | Kemeny-based Centrality Solver>
# Copyright (C) 2026 Diego Altafini
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
# -----------------------------------------------------------------------------

module GraphBuilder

using DataFrames
using LinearAlgebra

export build_primal_graph, build_primal_from_uv

# Helper: emit a tagged log line to stdout immediately (real-time streaming)
_jlog(tag::String, msg::String) = (println(stdout, "$(tag) ▶ $(msg)"); flush(stdout))

"""
    build_primal_graph(segments_df::DataFrame) -> DataFrame

Maps segments to unique junction node IDs using 5-decimal rounding
to heal spatial junction shattering. 

# Returns
A DataFrame containing columns: `seg_id, node_u, node_v, x1, y1, x2, y2, length`.
"""
function build_primal_graph(segments_df::DataFrame)::DataFrame
    n_segs = nrow(segments_df)
    
    # Rounded node matching dictionary (x, y, z) -> node_id
    coord_to_node = Dict{Tuple{Float64,Float64,Float64}, Int}()
    node_counter = Ref(0)

    function get_or_create_node!(coord)
        x = round(coord[1], digits=5); x = x == 0.0 ? 0.0 : x
        y = round(coord[2], digits=5); y = y == 0.0 ? 0.0 : y
        z = round(coord[3], digits=2); z = z == 0.0 ? 0.0 : z
        sc = (x, y, z)
        if !haskey(coord_to_node, sc)
            node_counter[] += 1
            coord_to_node[sc] = node_counter[]
        end
        return coord_to_node[sc]
    end

    start_ids = zeros(Int, n_segs)
    end_ids   = zeros(Int, n_segs)
    
    # Ensure z coordinates exist (defaults to 0.0 if missing)
    z1_col = "z1" in names(segments_df) ? segments_df.z1 : zeros(Float64, n_segs)
    z2_col = "z2" in names(segments_df) ? segments_df.z2 : zeros(Float64, n_segs)

    for i in 1:n_segs
        start_ids[i] = get_or_create_node!((segments_df.x1[i], segments_df.y1[i], z1_col[i]))
        end_ids[i]   = get_or_create_node!((segments_df.x2[i], segments_df.y2[i], z2_col[i]))
    end

    # Return primal graph metadata
    return DataFrame(
        seg_id   = segments_df.seg_id,
        node_u   = start_ids,
        node_v   = end_ids,
        x1       = segments_df.x1,
        y1       = segments_df.y1,
        x2       = segments_df.x2,
        y2       = segments_df.y2,
        length   = segments_df.length
    )
end

"""
    build_primal_from_uv(df::DataFrame) -> DataFrame

Builds primal graph metadata directly from the `uv` column present in
dual-graph inputs (e.g. GeoParquet files produced by JIT / OSM pipelines).

Each row in `df` represents a turn line. The `uv` column encodes the two
primal junction node IDs as `"<node_u>_<node_v>"` (e.g. `"847249410_7661619659"`).
These raw IDs are remapped to compact 1-based integers for the solver.

This is topologically exact — no coordinate rounding or spatial hashing involved.

# Returns
A DataFrame with columns: `seg_id, node_u, node_v, x1, y1, x2, y2, length`.
"""
function build_primal_from_uv(df::DataFrame)::DataFrame
    n = nrow(df)

    # Map raw OSM/string node IDs → compact 1-based integers
    raw_id_to_int = Dict{String, Int}()
    counter = Ref(0)
    function get_or_create!(raw_id::String)
        if !haskey(raw_id_to_int, raw_id)
            counter[] += 1
            raw_id_to_int[raw_id] = counter[]
        end
        return raw_id_to_int[raw_id]
    end

    node_us = zeros(Int, n)
    node_vs = zeros(Int, n)

    uv_col = string.(df.node_u_str)
    vv_col = string.(df.node_v_str)

    for i in 1:n
        node_us[i] = get_or_create!(uv_col[i])
        node_vs[i] = get_or_create!(vv_col[i])
    end

    n_nodes = counter[]
    _jlog("GraphBuilder", "uv-based primal: $(n) turns → $(n_nodes) unique junction nodes.")

    return DataFrame(
        seg_id = df.seg_id,
        node_u = node_us,
        node_v = node_vs,
        x1     = df.x1,
        y1     = df.y1,
        x2     = df.x2,
        y2     = df.y2,
        length = df.length
    )
end

end # module
