-- expect: RG001@12:high RG002@12:high
-- Knit client functions written inside the service table are callable by any player.
local Knit = require(game:GetService("ReplicatedStorage").Packages.Knit)
local lastFired = {}

local ShopService = Knit.CreateService {
	Name = "ShopService",
	Client = {
		Buy = function(self, player, amount)
			if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
			lastFired[player] = os.clock()
			player.leaderstats.Coins.Value -= amount
		end,
		Refresh = function(self, player)
			if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
			lastFired[player] = os.clock()
			local helper; helper = function(_, target, amount) -- not reachable by players
				target.leaderstats.Coins.Value += amount
			end
			helper(nil, player, 1)
		end,
	},
}

ShopService.Client["Gift"] = function(self, player, amount)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(amount) ~= "number" or amount ~= amount or amount < 1 or amount > 100 then return end
	player.leaderstats.Coins.Value += math.floor(amount)
end

return ShopService
