-- expect: RG003@11:high RG001@13:high
-- Any instance the client names is destroyed, and a client position places an explosion.
local allowed = {}

MotionRemote.OnServerEvent:Connect(function(player, projectile, position)
	if not table.find(allowed, player) then
		return
	end
	if os.clock() - (allowed[player] or 0) < 1 then return end
	allowed[player] = os.clock()
	projectile:Destroy()
	local explosion = Instance.new("Part", workspace)
	explosion.Position = position
end)
