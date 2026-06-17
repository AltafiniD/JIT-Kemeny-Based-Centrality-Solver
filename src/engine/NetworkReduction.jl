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

module NetworkReduction

using Graphs
using SimpleWeightedGraphs
using DataFrames
using SparseArrays

export reduce_graph

# Helper: emit a tagged log line to stdout immediately (real-time streaming)
_jlog(tag::String, msg::String) = (println(stdout, "$(tag) ▶ $(msg)"); flush(stdout))

"""
    reduce_graph(primal_meta::DataFrame, weights::Vector{Float64})
        -> (GR, mapback::Vector{Int}, reduced_weights::Vector{Float64})

Performs degree-2 vertex elimination on the primal graph defined by
`primal_meta` using the supplied edge weights (conductances).

# Returns
- `GR`               : Reduced `SimpleWeightedGraph`
- `mapback`          : Length-N vector; mapback[i] = edge index in GR
                       that original segment i maps to.
- `reduced_weights`  : Edge weight vector ordered to match `enumerate(edges(GR))`.
                       Critical: indices align 1:1 with the GR edge iteration order.
"""
function reduce_graph(primal_meta::DataFrame, weights::Vector{Float64})
    n_segs  = nrow(primal_meta)
    node_us = primal_meta.node_u
    node_vs = primal_meta.node_v

    # Build adjacency: node → list of (edge_index, neighbour_node)
    n_nodes = maximum(max.(node_us, node_vs))
    adj = [Tuple{Int,Int}[] for _ in 1:n_nodes]   # (edge_idx, neighbour)
    for i in 1:n_segs
        u, v = node_us[i], node_vs[i]
        push!(adj[u], (i, v))
        push!(adj[v], (i, u))
    end

    degree_vec = length.(adj)
    is_deg2    = degree_vec .== 2

    # Bucket pass: walk chains of degree-2 nodes → single merged edge
    # Uses series resistance rule: 1/w_combined = Σ 1/wᵢ
    visited_nodes   = falses(n_nodes)
    new_edges       = Tuple{Int,Int,Float64}[]   # (u, v, combined_weight)
    edge_bucket_map = zeros(Int, n_segs)         # original edge → bucket id
    next_new_edge   = n_segs                     # new edge slots start after originals

    for node in 1:n_nodes
        is_deg2[node] && continue
        visited_nodes[node] && continue

        for (e_start, nbr_start) in adj[node]
            edge_bucket_map[e_start] == 0 || continue

            # Walk the degree-2 chain
            chain_edges       = [e_start]
            chain_resistances = [1.0 / max(weights[e_start], 1e-12)]
            current_node      = nbr_start
            prev_edge         = e_start

            while is_deg2[current_node]
                neighbors = adj[current_node]
                t = neighbors[1]
                if t[1] == prev_edge
                    t = neighbors[2]
                end
                e_next, next_node = t
                push!(chain_edges, e_next)
                push!(chain_resistances, 1.0 / max(weights[e_next], 1e-12))
                prev_edge    = e_next
                current_node = next_node
            end

            # Cycle/loop check: do not contract chains that end back at the start node
            if current_node == node
                for e in chain_edges
                    edge_bucket_map[e] = e
                end
                continue
            end

            # Series conductance: 1/w_combined = Σ(1/wᵢ)
            w_combined = 1.0 / sum(chain_resistances)

            next_new_edge += 1
            push!(new_edges, (node, current_node, w_combined))

            for e in chain_edges
                edge_bucket_map[e] = next_new_edge
            end
        end
    end

    # Segments not in any chain keep their own index
    for i in 1:n_segs
        edge_bucket_map[i] == 0 && (edge_bucket_map[i] = i)
    end

    # Rebuild graph: merge parallel edges (conductances sum)
    surviving_edges = Dict{Tuple{Int,Int}, Float64}()

    # Original non-merged edges (epsilon-guarded)
    for i in 1:n_segs
        edge_bucket_map[i] == i || continue
        u = min(node_us[i], node_vs[i])
        v = max(node_us[i], node_vs[i])
        surviving_edges[(u,v)] = get(surviving_edges, (u,v), 0.0) + max(weights[i], 1e-12)
    end

    # Merged (reduced) chain edges
    for (u, v, w) in new_edges
        key = (min(u,v), max(u,v))
        surviving_edges[key] = get(surviving_edges, key, 0.0) + w
    end

    # Build reduced SimpleWeightedGraph GR and compact nodes
    edge_keys = collect(keys(surviving_edges))
    
    unique_nodes = unique(vcat([k[1] for k in edge_keys], [k[2] for k in edge_keys]))
    sort!(unique_nodes)
    node_map = Dict(n => i for (i, n) in enumerate(unique_nodes))
    n_nodes_r = length(unique_nodes)

    GR = SimpleWeightedGraph(n_nodes_r)
    for (uv, w) in zip(edge_keys, [surviving_edges[k] for k in edge_keys])
        new_u, new_v = node_map[uv[1]], node_map[uv[2]]
        add_edge!(GR, new_u, new_v, w)
    end

    # Build mapback: original segment i → edge index in GR
    edge_to_gr_idx = Dict{Tuple{Int,Int}, Int}(
        (min(src(e), dst(e)), max(src(e), dst(e))) => k
        for (k, e) in enumerate(edges(GR))
    )

    mapback = zeros(Int, n_segs)
    for i in 1:n_segs
        bid = edge_bucket_map[i]
        if bid <= n_segs
            # Unmapped original edge
            u = min(node_us[bid], node_vs[bid])
            v = max(node_us[bid], node_vs[bid])
        else
            # Chain-merged edge
            (u, v, _) = new_edges[bid - n_segs]
            u, v = min(u,v), max(u,v)
        end
        cu, cv = min(node_map[u], node_map[v]), max(node_map[v], node_map[u])
        mapback[i] = get(edge_to_gr_idx, (cu, cv), 0)
    end

    # Return weights in edges(GR) iteration order.
    reduced_weights = Float64[GR.weights[src(e), dst(e)] for e in edges(GR)]

    n_r = ne(GR)
    _jlog("NetworkReduction", "$(n_segs) segments → $(n_r) reduced edges ($(round(100*(1 - n_r/n_segs); digits=1))% reduction)")

    return GR, mapback, reduced_weights
end

end # module
