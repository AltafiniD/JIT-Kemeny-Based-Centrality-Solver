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

module Kementrality

using DataFrames
using SparseArrays
using LinearAlgebra
using Graphs
using SimpleWeightedGraphs

include("NetworkReduction.jl")
import .NetworkReduction: reduce_graph

export compute_kbc

# Helper: emit a tagged log line to stdout immediately (real-time streaming)
_jlog(tag::String, msg::String) = (println(stdout, "$(tag) ▶ $(msg)"); flush(stdout))

"""
    compute_kbc(primal_meta::DataFrame; use_reduction::Bool = true, reg::Float64 = 1e-5) -> DataFrame

Computes Kemeny-based Centrality (KBC) for each segment.
"""
function compute_kbc(primal_meta::DataFrame; use_reduction::Bool = true, reg::Float64 = 1e-5)::DataFrame
    n_segs = nrow(primal_meta)
    
    # assign conductance weights as 1 / length (minimum clamp to avoid division by zero)
    lengths = primal_meta.length
    weights = 1.0 ./ max.(lengths, 1e-9)

    # Variables for graph construction
    node_us = primal_meta.node_u
    node_vs = primal_meta.node_v
    n_nodes = maximum(max.(node_us, node_vs))

    # Build GR and mapback based on reduction flag
    if use_reduction
        _jlog("Kementrality", "Running with degree-2 vertex reduction...")
        GR, mapback, w_reduced = reduce_graph(primal_meta, weights)
    else
        _jlog("Kementrality", "Running without reduction (uncompressed graph)...")
        GR = SimpleGraph(n_nodes)
        for i in 1:n_segs
            add_edge!(GR, node_us[i], node_vs[i])
        end
        # Bypass costly dictionary and mapback array allocations entirely when reduction is disabled
        mapback = Int[]
    end

    n_nodes_gr = nv(GR)
    m_gr = ne(GR)

    # Build A and w_gr for the entire graph
    if use_reduction
        I_idx, J_idx, V_vals = Int[], Int[], Float64[]
        for (k, e) in enumerate(edges(GR))
            u, v = src(e), dst(e)
            w = w_reduced[k]
            push!(I_idx, u); push!(J_idx, v); push!(V_vals, w)
            push!(I_idx, v); push!(J_idx, u); push!(V_vals, w)
        end
        A = sparse(I_idx, J_idx, V_vals, n_nodes_gr, n_nodes_gr)
        w_gr = w_reduced
    else
        I_idx, J_idx, V_vals = Int[], Int[], Float64[]
        for i in 1:n_segs
            u, v = node_us[i], node_vs[i]
            w = weights[i]
            push!(I_idx, u); push!(J_idx, v); push!(V_vals, w)
            push!(I_idx, v); push!(J_idx, u); push!(V_vals, w)
        end
        A = sparse(I_idx, J_idx, V_vals, n_nodes, n_nodes)
        w_gr = Float64[A[src(e), dst(e)] for e in edges(GR)]
    end

    _jlog("Kementrality", "Solving on entire graph ($(n_nodes_gr) nodes, $(m_gr) edges)...")
    centrality = _solve_filtered_cholesky(A, w_gr, GR, reg)

    # Map back to original segments
    raw_k = fill(NaN, n_segs)
    if use_reduction
        for i in 1:n_segs
            rid = mapback[i]
            if rid >= 1 && rid <= m_gr
                raw_k[i] = centrality[rid]
            end
        end
    else
        edge_to_idx = Dict{Tuple{Int,Int}, Int}()
        for (k, e) in enumerate(edges(GR))
            edge_to_idx[(min(src(e), dst(e)), max(src(e), dst(e)))] = k
        end
        for i in 1:n_segs
            key = (min(node_us[i], node_vs[i]), max(node_us[i], node_vs[i]))
            if haskey(edge_to_idx, key)
                raw_k[i] = centrality[edge_to_idx[key]]
            end
        end
    end

    # log1p normalization
    log_k = log1p.(max.(raw_k, 0.0))

    return DataFrame(
        seg_id = primal_meta.seg_id,
        KBC = raw_k,
        KBC_log = log_k
    )
end

"""
    _solve_filtered_cholesky(A, w_reduced, GR, reg) -> Vector{Float64}

Solves regularized sparse KBC equations using exact Cholesky trace updates.
"""
function _solve_filtered_cholesky(A::SparseMatrixCSC{Float64,Int}, w_reduced::Vector{Float64}, GR, reg::Float64)
    n = size(A, 1)
    m = ne(GR)
    d = vec(sum(A, dims=2))
    
    # Memory safety check
    total_ram = Sys.total_memory() / 1024^3
    free_ram_raw = try Sys.free_memory() / 1024^3 catch; total_ram * 0.5 end
    free_ram = max(free_ram_raw, total_ram * 0.25)
    
    t_count = Threads.nthreads()
    # Footprint: ~0.4GB base + sparse factor footprint (~n * 1KB) + thread vector workspaces (T * n * 400B)
    est_ram = 0.4 + (n * (1000 + t_count * 400)) / 1024^3
    
    _jlog("Kementrality", "Memory Check: $(round(free_ram_raw; digits=2)) GB Free ($(round(free_ram; digits=2)) GB usable) | Estimated KBC RAM footprint: $(round(est_ram; digits=2)) GB (threads=$(t_count))")
    
    if est_ram > free_ram
        _jlog("Kementrality", "[WARN] Low Memory Warning: Estimated RAM footprint ($(round(est_ram; digits=2)) GB) exceeds usable RAM ($(round(free_ram; digits=2)) GB). The solver may run out of memory and crash!")
    end
    
    # T = D(1 + reg) - A
    # Diagonal shifting to ensure strict positive-definiteness and numerical stability in factorization
    epsilon = 1e-15 .* sin.(1:n)
    T = spdiagm(0 => d .* (1.0 + reg) .+ epsilon) - A
    
    # Sparse Cholesky factorization (Symmetric)
    _jlog("Kementrality", "Running Cholesky factorisation on $(n)×$(n) matrix...")
    F = cholesky(Symmetric(T))
    _jlog("Kementrality", "Cholesky factorised. Solving $(m) edges on $(Threads.nthreads()) thread(s)...")
    
    td = F \ d
    dtd = sum(d .* td)
    sd = sum(d)
    sdtd = dtd + sd

    centrality = zeros(Float64, m)
    edges_arr = collect(edges(GR))

    # Atomic progress tracking — fires exactly once per 1% band
    report_step      = max(1, m ÷ 100)
    edges_completed  = Threads.Atomic{Int}(0)
    last_reported    = Threads.Atomic{Int}(0)

    Threads.@threads for k in 1:m
        e = edges_arr[k]
        u, v = src(e), dst(e)
        Aij = w_reduced[k]
        
        # Allocate thread-safe local vectors to prevent data races and CHOLMOD workspace corruption
        v_vec = zeros(Float64, n)
        v_vec[u] = 1.0; v_vec[v] = -1.0
        
        # Thread-safe backsolve
        w_vec = F \ v_vec
        
        # Compute dw = sum(d .* w_vec)
        dw = 0.0
        for i in 1:n
            dw += d[i] * w_vec[i]
        end
        
        # Compute x-dependent elements without allocating the entire x vector
        factor = dw / sdtd
        
        # Compute x-dependent elements without allocating the entire x vector
        beta_sum = 0.0
        for i in 1:n
            x_i = w_vec[i] - factor * td[i]
            beta_sum += x_i^2 * d[i]
        end
        cache_term = beta_sum
        beta = Aij * cache_term
        
        x_u = w_vec[u] - factor * td[u]
        x_v = w_vec[v] - factor * td[v]
        alpha = Aij * (x_u - x_v)
        
        ce = beta / (1.0 - alpha)
        if ce > 0.5 / reg
            ce = abs(ce - 1.0 / reg)
        end
        
        centrality[k] = ce

        # Progress: advance atomic counter, emit log at each new 1% band
        count = Threads.atomic_add!(edges_completed, 1) + 1
        band  = count ÷ report_step
        prev  = Threads.atomic_add!(last_reported, 0)
        if band > prev && band <= 100
            if Threads.atomic_cas!(last_reported, prev, band) == prev
                pct = min(band, 100)
                _jlog("Kementrality", "  ▶ Solver $(pct)% complete ($(count) / $(m) edges)")
            end
        end
    end
    
    _jlog("Kementrality", "Solver complete. All $(m) edges processed.")
    return centrality
end

end # module
